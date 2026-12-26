# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Рисование частиц эффектов игры поверх готового кадра тела: вершины и точки считают графы игры (effect_graph.py),
здесь — камера, растеризация, текстуры, свет съёмки и наложение по глубине.

Цвета — линейные; тело и пол остаются как в кадре Blender: частицы только ложатся сверху. Свет — тот же, что в
boss_clips_blend.py: солнце и ровный фон."""
import copy
import math
import re
import struct

import numpy as np

import boss_model
import effect_graph as G
import effect_light as L
import effect_sim as X
import game_files
from effect_graph import PART, PIX, UNI, V, VERT

FLIP = np.array([1.0, -1.0, -1.0])              # оси игры ↔ оси Blender
HALF = math.tan(math.atan(18.0 / 50.0))         # полуширина кадра на единицу глубины (объектив 50 мм, кадр 36 мм)
SUN, SKY = 4.0 / math.pi, np.array([0.35, 0.35, 0.38]) * 0.8
BIG = 1e9
SMEAR = 24                                      # шагов в размытии нарисованного
CLOUD = 3.0                                     # клуб рассеивает свет источника во все стороны: с обратной стороны он вдвое темнее, а не чёрный (recipe 2)
GRAINS = 8                                      # столько точек экрана игры — на точку кадра в размытии в миг удара
STEPS = 15                                      # … и не больше стольких, когда волна размазывает готовую картинку
HAZE = 0.45                                     # что летит в воздухе — пыль, волны, брызги, хвосты снарядов — без прибавки света, которую съёмка даёт телу (boss_clips.LIGHT)
HIGH = 250.0                                    # выше этого над полом вещь видна и за краем пятна света
ADDED = 0.35                                    # …а то, что складывается с полом, — ещё слабее: пол съёмки темнее игрового
SPOT = 0.9                                      # в середине пятна света пыль светлее, чем за его краем, во столько раз (сверх единицы) — как и сам пол
LYING, LOW = 0.1, 15.0                          # свет, который отражают лужи и капли на полу, — слабее во столько раз, но не темнее самого пола; выше LOW единиц — уже не на полу
OVER = np.array([2.68, 5.06, 7.74], np.float32)       # собственное сияние того, что лежит на полу целиком (трещины, лужи), — ярче во столько раз, во сколько пол съёмки светлее земли у босса: по каналам, оттенок остаётся свой
EVEN = 0.75                                     # дым освещён со всех сторон почти поровну: в подземельях боссов солнца нет, у клубов нет чёрной изнанки
SHARP = -1.0                                    # рисунок берётся на уровень подробнее: кадр потом сводится вдвое, и мелкая грязь не пропадает
SMALL = 2.8                                     # …а дым (способы DownScaled…) игра рисует в уменьшенный кадр, и подробнее его точки рисунка нет: клубы мягкие.
                                                # Во сколько раз он меньше, в файлах не сказано; вчетверо — по записям боя (1440p: 1,43 точки на единицу)
TILT = 49.6                                     # наклон камеры игры (по овалу норы на записи боя)
WHOLE = True 
TEST = 128                                      # порог непрозрачности у способов AlphaTest, когда материал своего не задал
WIDE = np.array([1792.0, 1008.0])                # экран игры у босса, единиц игры (по записям боёв): мера, в которой проходы Shimmer задают сдвиг
BENT = 0.05                                     # …и какая доля экрана — единица сдвига
HOT = 60.0                                      # ярче на кадре уже не различить; дым делит цвет на непрозрачность, а она бывает нулём


def to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, np.power(np.maximum((c + 0.055) / 1.055, 0.0), 2.4))


def to_srgb(c):
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


class Camera:
    """Камера петли (camera.json: look, dist в осях Blender) со сдвигом root; наружу — оси игры."""

    def __init__(self, look, dist, root=(0.0, 0.0, 0.0), pitch=40.0, yaw=200.0):
        p, a = math.radians(pitch), math.radians(yaw)
        back = np.array([math.sin(a) * math.cos(p), -math.cos(a) * math.cos(p), math.sin(p)])
        right = np.array([math.cos(a), math.sin(a), 0.0])
        self.spot = ((np.asarray(look, float) * [0.5, 0.5, 0.0] + np.asarray(root, float)) * FLIP)[:2]
        look = np.asarray(look, float) + np.asarray(root, float)
        self.pos = (look + back * dist) * FLIP
        self.forward, self.right, self.up = -back * FLIP, right * FLIP, np.cross(right, -back) * FLIP
        self.look, self.dist = look * FLIP, dist
        self.lean = math.tan(p) / math.tan(math.radians(TILT))               # во сколько раз пол за спрайтом у камеры игры ближе, чем у этой
        s = (math.radians(45.0), a + math.radians(30.0))                     # солнце: наклон 45°, поворот камеры + 30°
        ray = np.array([-math.sin(s[1]) * math.sin(s[0]), math.cos(s[1]) * math.sin(s[0]), -math.cos(s[0])])
        self.sun = -ray * FLIP                                               # откуда светит
        self.picture = None                                                  # что уже нарисовано в кадре (Frame.add)
        self.lamps = ()                                                      # точечный свет: [(место, цвет, радиус)]

    def moved(self, by):
        """Та же камера, сдвинутая вместе со сценой."""
        c = copy.copy(self)
        c.pos, c.look, c.spot = self.pos + by, self.look + by, self.spot + by[:2]
        return c

    def view(self, p):
        """Точки → (вправо, вверх, глубина) в единицах кадра −1…1."""
        d = p - self.pos
        z = d @ self.forward
        k = 1.0 / np.maximum(z, 1e-3) / HALF
        return np.stack([(d @ self.right) * k, (d @ self.up) * k, z], 1)

    def screen(self, p, side):
        v = self.view(p)
        return np.stack([(v[:, 0] + 1) * side / 2, (1 - v[:, 1]) * side / 2, v[:, 2]], 1)

    def project(self, p):
        """Место точки на экране игры: доли ширины и высоты от левого верхнего угла и глубина."""
        v = self.view(np.asarray(p, float)[:, :3])
        k = HALF * self.dist / WIDE
        return np.stack([0.5 + v[:, 0] * k[0], 0.5 - v[:, 1] * k[1], v[:, 2]], 1)

    def ray_length(self, pix, side):
        """Насколько луч точки кадра длиннее глубины."""
        x = ((pix % side) + 0.5) * 2 / side - 1
        y = 1 - ((pix // side) + 0.5) * 2 / side
        return np.sqrt(1 + (x * x + y * y) * HALF * HALF)

    def points(self, pix, z, side):
        """Точки сцены под точками кадра на глубине z."""
        x = ((pix % side) + 0.5) * 2 / side - 1
        y = 1 - ((pix // side) + 0.5) * 2 / side
        return (self.pos + z[:, None] * (self.forward + (x[:, None] * self.right + y[:, None] * self.up) * HALF)).astype(np.float32)

    def lying(self, pix, z, side):
        """Сколько пола видно под точкой кадра на глубине z: 1 — в середине пятна, 0 — за его краем; и то, что летит, гаснет не
        сразу: на высоте HIGH оно видно везде. Пятно — как у съёмки: полуширина 0,85 кадра, середина между боссом и целью."""
        x = ((pix % side) + 0.5) * 2 / side - 1
        y = 1 - ((pix // side) + 0.5) * 2 / side
        p = self.pos + z[:, None] * (self.forward + (x[:, None] * self.right + y[:, None] * self.up) * HALF)
        r = np.hypot(p[:, 0] - self.spot[0], p[:, 1] - self.spot[1]) / (0.85 * HALF * self.dist)
        low = np.clip(1.0 + p[:, 2] / HIGH, 0.0, 1.0)
        return (1.0 - low * np.clip((r - 0.7) / 0.3, 0.0, 1.0)).astype(np.float32)

    def bright(self, pix, z, side):
        """Во сколько раз светлее пыль и дымка в пятне света: в его середине — на SPOT, у края — ни на сколько."""
        p = self.points(pix, z, side)
        r = np.hypot(p[:, 0] - self.spot[0], p[:, 1] - self.spot[1]) / (0.85 * HALF * self.dist)
        return (1.0 + SPOT * np.clip(1.0 - r, 0.0, 1.0)).astype(np.float32)[:, None]

    def floor_depth(self, side, z=0.0):
        """Глубина пола (плоскость z) в каждой точке кадра."""
        t = (np.arange(side) + 0.5) * 2 / side - 1
        x, y = np.meshgrid(t, -t)
        ray = self.forward[None, None] + (x[..., None] * self.right + y[..., None] * self.up) * HALF
        k = (z - self.pos[2]) / np.where(np.abs(ray[..., 2]) < 1e-9, 1e-9, ray[..., 2])
        return np.where(k > 0, k, BIG).astype(np.float32)


# ---------- текстуры

# несжатые форматы, которых Pillow не читает: номер DXGI → (тип числа, сколько на точку, делитель)
PLAIN = {2: ('<f4', 4, 1), 10: ('<f2', 4, 1), 11: ('<u2', 4, 65535), 16: ('<f4', 2, 1), 34: ('<f2', 2, 1), 35: ('<u2', 2, 65535), 41: ('<f4', 1, 1),
         49: ('u1', 2, 255), 54: ('<f2', 1, 1), 56: ('<u2', 1, 65535), 61: ('u1', 1, 255)}


# сжатые: байтов на квадрат 4 × 4 точки
BLOCK = {71: 8, 72: 8, 80: 8, 81: 8, 74: 16, 75: 16, 77: 16, 78: 16, 83: 16, 84: 16, 95: 16, 96: 16, 98: 16, 99: 16}
OLD_BLOCK = {b'DXT1': 8, b'DXT3': 16, b'DXT5': 16, b'ATI1': 8, b'BC4U': 8, b'ATI2': 16, b'BC5U': 16}


def pictures(raw):
    """Текстура (.dds) числами — от полной до самой мелкой из копий, лежащих в файле: высота × ширина × 4; недостающие
    каналы — 0, непрозрачность — 1. Копии берутся из файла: мелкие капли в них художник уберёг от размывания."""
    h, w = struct.unpack_from('<II', raw, 12)
    dx = raw[84:88] == b'DX10'
    head, fmt = (148, int.from_bytes(raw[128:132], 'little')) if dx else (128, 0)
    kind, block = PLAIN.get(fmt) if dx else None, BLOCK.get(fmt) if dx else OLD_BLOCK.get(raw[84:88])
    out, at = [], head
    for level in range(max(struct.unpack_from('<I', raw, 28)[0], 1)):
        a, b = max(w >> level, 1), max(h >> level, 1)
        if kind:
            size = a * b * kind[1] * np.dtype(kind[0]).itemsize
        elif block:
            size = max((a + 3) // 4, 1) * max((b + 3) // 4, 1) * block
        else:
            return [np.asarray(game_files.open_dds(raw).convert('RGBA'), np.float32) / 255.0]
        if at + size > len(raw):
            break
        if kind:
            m = np.zeros((b, a, 4), np.float32)
            m[..., 3] = 1.0
            m[..., :kind[1]] = np.nan_to_num(np.frombuffer(raw, kind[0], a * b * kind[1], at).reshape(b, a, kind[1]).astype(np.float32) / kind[2])
        else:
            top = bytearray(raw[:head])
            struct.pack_into('<II', top, 12, b, a)
            struct.pack_into('<I', top, 20, size)
            struct.pack_into('<I', top, 28, 1)
            m = np.asarray(game_files.open_dds(bytes(top) + raw[at:at + size]).convert('RGBA'), np.float32) / 255.0
        out.append(m)
        at += size
    return out


class Textures:
    """Текстуры игры с уменьшенными копиями; dds(путь) — байты текстуры из файлов игры."""

    def __init__(self, dds, log=None, decoded=None):
        self.dds, self.log, self.known = dds, log or (lambda s: None), {}
        self.decoded = {} if decoded is None else decoded      # разобранные картинки — общие у нескольких петель

    def get(self, path, srgb=False):
        if not path:
            return None
        key = (path, bool(srgb))
        if key not in self.known:
            try:
                raw = self.dds(path)                            # байты читаются и для готовой картинки: чтение записывается
                if key in self.decoded:
                    self.known[key] = self.decoded[key]
                    return self.known[key]
                mips = pictures(raw)
            except (KeyError, NotImplementedError, OSError, ValueError) as e:
                self.log('текстура не прочиталась: %s (%s)' % (path, type(e).__name__))
                self.known[key] = None
                return None
            if srgb:
                mips = [np.concatenate([to_linear(a[..., :3]).astype(np.float32), a[..., 3:]], 2) for a in mips]
            while min(mips[-1].shape[:2]) > 1:
                m = mips[-1]
                h, w = m.shape[0] // 2 * 2, m.shape[1] // 2 * 2
                mips.append((m[0:h:2, 0:w:2] + m[1:h:2, 0:w:2] + m[0:h:2, 1:w:2] + m[1:h:2, 1:w:2]) * 0.25)
            self.known[key] = self.decoded[key] = mips
        return self.known[key]


PORTION = 1 << 15                               # точек за раз: память под большие черновики Windows каждый раз выдаёт заново, и на это
ROOM = 100_000                                  # уходила треть времени; ROOM — сколько точек прохода считается сразу


def bilinear(img, uv, edges=(False, False)):
    """Выборка с повтором картинки за краем; edges — по каким осям (u, v) за краем тянется крайняя точка."""
    out = np.empty((len(uv), 4), np.float32)
    for a in range(0, len(uv), PORTION):
        _bilinear(img, uv[a:a + PORTION], out[a:a + PORTION], edges)
    return out


def _bilinear(img, uv, out, edges):
    h, w = img.shape[:2]
    flat = img.reshape(-1, 4)
    x = uv[:, 0] * w - 0.5
    y = uv[:, 1] * h - 0.5
    x = np.where(np.isfinite(x), x, 0.0)
    y = np.where(np.isfinite(y), y, 0.0)
    x0, y0 = np.floor(x), np.floor(y)
    fx, fy = (x - x0).astype(np.float32)[:, None], (y - y0).astype(np.float32)[:, None]
    (x0, x1), (y0, y1) = _pair(x0, w, edges[0]), _pair(y0, h, edges[1])
    y0 *= w
    y1 *= w
    gx = 1 - fx
    np.multiply(np.take(flat, y0 + x0, 0), gx, out=out)        # np.take и сложение на месте — вдвое быстрее, а точки те же
    out += np.take(flat, y0 + x1, 0) * fx
    out *= 1 - fy
    low = np.take(flat, y1 + x0, 0) * gx
    low += np.take(flat, y1 + x1, 0) * fx
    low *= fy
    out += low


def _pair(a, n, held):
    """Две соседние точки рисунка по одной оси: за краем он повторяется или (held) стоит крайняя."""
    if held:
        return np.clip(a, 0, n - 1).astype(np.int64), np.clip(a + 1, 0, n - 1).astype(np.int64)
    a = np.mod(a, n).astype(np.int64)
    b = a + 1
    b[b == n] = 0
    return a, b


def at_level(mips, uv, level, edges=(False, False)):
    """Выборка между двумя уменьшенными копиями: level — массив по точкам или число."""
    top = len(mips) - 1
    level = np.clip(level, 0, top)
    if np.ndim(level) == 0:
        i = int(level)
        f = float(level) - i
        a = bilinear(mips[i], uv, edges)
        return a if f < 0.02 or i == top else a * (1 - f) + bilinear(mips[i + 1], uv, edges) * f
    out = np.empty((len(uv), 4), np.float32)
    base = np.floor(level).astype(np.int64)
    for i in np.unique(base):
        at = np.flatnonzero(base == i)
        f = (level[at] - i).astype(np.float32)[:, None]
        a = bilinear(mips[i], uv[at], edges)
        if i < top and f.max() > 0.02:
            a = a * (1 - f) + bilinear(mips[i + 1], uv[at], edges) * f
        out[at] = a
    return out


# ---------- растеризация

def spread(n):
    """Номера внутри рядов длиной n, что лежат подряд: 0…n₀−1, 0…n₁−1, …"""
    end = np.cumsum(n)
    return np.arange(end[-1] if len(n) else 0) - np.repeat(end - n, n)


def raster(xy, tri, side, room=200_000, shown=None, owner=None):
    """Треугольники → точки кадра: (номер треугольника, номер точки, веса вершин n×3). Общий край двух треугольников
    достаётся одному из них. В каждой строке кадра проверяются только точки между сторонами и по две за ними. shown —
    места частиц (Shown), остальное пропускается; owner — чья вершина."""
    a, b, c = xy[tri[:, 0]], xy[tri[:, 1]], xy[tri[:, 2]]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    lo = np.floor(np.minimum(np.minimum(a, b), c) - 0.5).astype(np.int64)
    hi = np.ceil(np.maximum(np.maximum(a, b), c) - 0.5).astype(np.int64)
    lo, hi = np.maximum(lo, 0), np.minimum(hi, side - 1)
    good = np.flatnonzero((np.abs(area) > 1e-9) & (hi >= lo).all(1) & np.isfinite(area))
    T, P, W = [np.zeros(0, np.int64)], [np.zeros(0, np.int64)], [np.zeros((0, 3), np.float32)]
    if not len(good):
        return T[0], P[0], W[0]
    tall = hi[good, 1] - lo[good, 1] + 1
    t = np.repeat(good, tall)                                  # строки кадра, треугольник за треугольником
    y = lo[t, 1] + spread(tall)
    sg, left, right, edges = np.sign(area)[t], lo[t, 0], hi[t, 0], []
    close = (np.abs(np.stack([a, b, c])).max((0, 2)) < 1e6)[t]    # у вершины далеко за кадром место стороны вышло бы неточным
    for p, q in ((b, c), (c, a), (a, b)):
        dx, dy = (q[:, 0] - p[:, 0])[t], (q[:, 1] - p[:, 1])[t]
        up = dx * (y + 0.5 - p[t, 1])
        with np.errstate(divide='ignore', invalid='ignore', over='ignore'):
            x = np.clip(up / dy + p[t, 0] - 0.5, -1e9, 1e9)    # где сторона пересекает строку: внутри — правее её или левее
        left = np.maximum(left, np.where(close & (dy * sg < 0), x, 0.0).astype(np.int64) - 2)
        right = np.minimum(right, np.where(close & (dy * sg > 0), x, side).astype(np.int64) + 2)
        edges.append((up, dy, p[t, 0], (dy * sg < 0) | ((dy == 0) & (dx * sg > 0))))
    if shown is not None:
        base, left, right = shown.rows(owner[tri[t, 0]], y, left, right)
    n = np.maximum(right - left + 1, 0)
    rows = np.flatnonzero(n)
    ends, at = np.cumsum(n[rows]), 0
    while at < len(rows):                                      # большие облака — по частям
        e = max(int(np.searchsorted(ends, (ends[at - 1] if at else 0) + room, side='right')), at + 1)
        r, at = rows[at:e], e
        m = n[r]
        x = np.repeat(left[r], m) + spread(m)
        each = lambda v: np.repeat(v[r], m)
        if shown is not None:
            here = np.flatnonzero(shown.map[each(base) + (x >> 1)])
            x, line = x[here], np.repeat(r, m)[here]
            each = lambda v: v[line]
        ok, w = True, []
        for up, dy, px, edge in edges:
            v = (each(up) - each(dy) * (x + 0.5 - each(px))) * each(sg)
            ok = ok & ((v > 0) | ((v == 0) & each(edge)))
            w.append(v)
        on = np.flatnonzero(ok)
        who = each(t)[on]
        T.append(who)
        P.append(each(y)[on] * side + x[on])
        total = np.abs(area)[who]
        W.append(np.stack([v[on] / total for v in w], 1).astype(np.float32))
    return np.concatenate(T), np.concatenate(P), np.concatenate(W)


class Shown:
    """Где частицы что-то показали на сетке side × side — для сетки, которая вдвое чаще: молнии занимают малую долю своих
    картинок, остальное прозрачно. Место — точка, где видно хоть что-то, с краем в edge точек. Из прозрачного берётся одна
    точка на SPARE: по ним видно, насколько мелко рисунок лежит во всей частице (DrawEnv.level)."""

    def __init__(self, who, pix, seen, side, edge):
        y, x, n = pix // side, pix % side, int(who.max()) + 1
        low, high = np.full((2, n), side), np.full((2, n), -1)
        for k, v in enumerate((y, x)):
            np.minimum.at(low[k], who, v)
            np.maximum.at(high[k], who, v)
        tall, wide = np.where(high[0] < 0, 0, high - low + 2 * edge + 1)
        area = tall * wide
        self.start = np.cumsum(area) - area
        self.low, self.tall, self.wide, self.side = low - edge, tall, wide, side
        on = np.zeros(int(area.sum()), bool)
        at = self.start[who] + (y - self.low[0][who]) * wide[who] + x - self.low[1][who]
        on[at[seen]] = True
        for _ in range(edge):
            q = np.flatnonzero(on)
            on[q + 1] = on[q - 1] = True
        q = np.flatnonzero(on)
        step = np.repeat(wide, area)[q]
        for k in range(1, edge + 1):
            on[q + k * step] = on[q - k * step] = True
        on[np.repeat(area < SMALL_TILE, area)] = True
        few = np.zeros(len(on), bool)
        few[at[(x + 5 * y) % SPARE == 0]] = True
        # 1 — место, 2 — точка из прозрачного; в конце — строка для частиц, которых прежняя сетка не увидела вовсе
        self.map = np.concatenate([np.where(on, 1, np.where(few, 2, 0)), np.ones(side + 1, np.int64)]).astype(np.uint8)
        self.whole = np.concatenate([area == 0, [True]])

    def _of(self, who):
        """(номер частицы, видела ли её прежняя сетка)."""
        p = np.minimum(who, len(self.whole) - 1)
        free = self.whole[p]
        return np.where(free, 0, p), free

    def rows(self, who, y, left, right):
        """Строки частой сетки y частиц who: (где в map лежит нулевая точка строки, левый и правый край)."""
        p, free = self._of(who)
        a = (y >> 1) - self.low[0][p]
        base = np.where(free, len(self.map) - self.side - 1, self.start[p] + a * self.wide[p] - self.low[1][p])
        inside = free | ((a >= 0) & (a < self.tall[p]))
        left = np.where(free, left, np.maximum(left, 2 * self.low[1][p]))
        right = np.where(free, right, np.minimum(right, 2 * (self.low[1][p] + self.wide[p]) - 1))
        return base, left, np.where(inside, right, left - 1)

    def weights(self, who, pix):
        """Сколько соседних пар точек всей частицы представляет пара, начатая в точке частой сетки."""
        side = 2 * self.side
        base, *_ = self.rows(who, pix // side, 0, side)
        return np.where(self.map[base + (pix % side >> 1)] == 2, np.float32(2 * SPARE), np.float32(1.0))


def surface(screen, tri, side, pos):
    """Глубина непрозрачной сетки и сглаженная нормаль в каждой точке кадра."""
    e = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    nrm = np.stack([np.bincount(tri.ravel(), np.repeat(e[:, c], 3), len(pos)) for c in range(3)], 1)
    t, p, w = raster(screen[:, :2], tri, side)
    w = w / screen[tri[t], 2]
    z = 1.0 / np.maximum(w.sum(1), 1e-9)
    out, normal = np.full(side * side, BIG, np.float32), np.zeros((side * side, 3), np.float32)
    far = np.argsort(-z, kind='stable')                        # ближняя точка ложится последней
    out[p[far]] = z[far]
    normal[p[far]] = G.unit((nrm[tri[t]] * w[..., None]).sum(1))[far]
    return out, normal


def depth_map(screen, tri, side):
    """Карта глубины непрозрачной сетки."""
    t, p, w = raster(screen[:, :2], tri, side)
    z = 1.0 / np.maximum((w / screen[tri[t], 2]).sum(1), 1e-9)
    out = np.full(side * side, BIG, np.float32)
    np.minimum.at(out, p, z.astype(np.float32))
    return out


# ---------- узлы рисования

class DrawEnv(X.Env):
    """Кадр рисования одного прохода: вершины сетки по частицам, затем точки кадра."""
    nodes = dict(X.NODES)

    def __init__(self, textures, camera, above=0.0):
        super().__init__()
        self.textures, self.camera, self.above = textures, camera, above
        self.heavy = None                                      # сколько пар точек представляет пара, если взяты не все (Shown.weights)
        self.slope = self.plain = None                         # у лент и искажений: на сколько u и v меняются за точку кадра вправо и вниз; сами u и v
        self.keen = SHARP
        self.lean, self.toward = 1.0, 0.0
        self.soil = None                                       # пол под точками — слою, который берёт цвет у земли (Pass._soil)
        self.blow = 0.0                                        # размытие в миг удара (Pass.smears): во сколько раз ярче по правилу; 0 — не оно
        self.spare = None                                      # …и его свет ярче белого
        self.own = None                                        # картинки материала тела — проходу, который его наследует (Glow)

    # ----- текстуры

    def texture(self, path, srgb):
        return self.textures.get(path, srgb)

    def sample(self, run, tex, uv, d, lod, edges=(False, False)):
        if lod is not None:
            return at_level(tex, uv, float(lod), edges).astype(run.dtype)
        if d == PIX:
            return at_level(tex, uv, self.level(uv, tex), edges).astype(run.dtype)
        return at_level(tex, uv, 0.0, edges).astype(run.dtype)

    def level(self, uv, tex):
        """Насколько мелко рисунок лежит в кадре — уровень уменьшенной копии по частицам: среднее log2 шага рисунка между
        соседними точками."""
        h, w = tex[0].shape[:2]
        total, number = np.zeros(self.count), np.zeros(self.count)
        size = np.array([w, h], np.float32)
        far = lambda a, i, j: np.abs(np.take(a, j) - np.take(a, i))
        step = lambda a, i, j: np.log2(np.maximum(np.maximum(far(a[:, 0], i, j) * size[0], far(a[:, 1], i, j) * size[1]), 1e-3))
        for i, j in self.near:
            if len(i):
                l = step(uv, i, j)
                if self.slope is not None:
                    l = l - step(self.plain, i, j)             # во сколько раз материал сжал рисунок против самой ленты
                who, w = self.part_of[PIX][i], None
                if self.heavy is not None:
                    w = np.minimum(self.heavy[i], self.heavy[j])
                    l = l * w
                total += np.bincount(who, l, self.count)
                number += np.bincount(who, w, self.count)
        if self.slope is not None:                             # где лента или волна к камере ребром, рисунок лежит мельче, чем рядом
            own = np.log2(np.maximum(np.sqrt(((self.slope * size) ** 2).sum(2)).max(1), 1e-3))
            return np.maximum(own + (total / np.maximum(number, 1))[self.part_of[PIX]] + self.keen, 0.0)
        mean = np.where(number > 0, total / np.maximum(number, 1), self.coarse(size))
        return np.maximum(mean + self.keen, 0.0)[self.part_of[PIX]]

    def coarse(self, size):
        return math.log2(max(float(size.max()) / 4.0, 1.0))

    def sample_grad(self, run, tex, uv, d):
        """Значение и наклон по u и v (по соседним точкам рисунка)."""
        h, w = tex[0].shape[:2]
        lv = self.level(uv, tex) if d == PIX else 0.0
        st = np.exp2(lv) if d == PIX else 1.0
        ex, ey = np.zeros_like(uv), np.zeros_like(uv)
        ex[:, 0], ey[:, 1] = st / w, st / h
        a = lambda q: at_level(tex, q, lv).astype(run.dtype)
        c = a(uv)
        return c, (a(uv + ex) - a(uv - ex)) / (2 * ex[:, :1]), (a(uv + ey) - a(uv - ey)) / (2 * ey[:, 1:])

    # ----- области

    def interpolate(self, a):
        if len(a) == 1:
            return a
        a, n = a.astype(np.float32), len(self.weights)
        out = np.empty((n,) + a.shape[1:], np.float32)
        for k in range(0, n, PORTION):
            to = out[k:k + PORTION]
            for i, c in enumerate(self.corners):
                part = np.take(a, c[k:k + PORTION], 0)
                part *= self.weights[k:k + PORTION, i:i + 1]
                if i:
                    to += part
                else:
                    to[:] = part
        return out

    # ----- глубина того, что уже в кадре

    def behind(self):
        return self.scene[self.pixel][:, None]

    def depth_gap(self, run, p):
        """Сколько от точки частицы до поверхности за ней вдоль взгляда. Спрайт повёрнут к камере, и чем положе она смотрит, тем дальше
        пол за ним: наша стоит положе игровой, и дым таял бы у земли позже, чем в бою, — поэтому мера — от камеры игры (lean). Сдвиг своей
        глубины (toward) идёт вдоль взгляда и от наклона не зависит."""
        z = ((p - np.asarray(self.camera.pos)) @ self.camera.forward)[:, None]
        gap = (self.behind() - z) * self.rays[:, None]
        if self.lean != 1.0:
            gap = (gap - self.toward) * self.lean + self.toward
        return gap.astype(run.dtype)

    def depth_point(self, run, p):
        ray = p - np.asarray(self.camera.pos)
        z = (ray @ self.camera.forward)[:, None]
        return (np.asarray(self.camera.pos) + ray * np.minimum(self.behind(), 1e6) / np.maximum(z, 1e-3)).astype(run.dtype)


def draw_node(names):
    def reg(f):
        for n in names.split():
            DrawEnv.nodes[n] = f
        return f
    return reg


@draw_node('ReadParticleVertexId ReadParticleVertexGroupId')
def _vertex_id(run, inst, key):
    return {'id': V(PART, np.arange(run.env.count)[:, None].astype(run.dtype)), 'visible': run.uniform(1.0), 'out_connection': run.uniform(0.0)}


for _node, _attr in (('VertexLocalPosition', 'mesh_pos'), ('VertexLocalUV', 'mesh_uv'), ('VertexLocalNormal', 'mesh_nrm'), ('VertexLocalTangent', 'mesh_tan'), ('VertexLocalGroupID', 'mesh_part')):
    DrawEnv.nodes[_node] = (lambda a: lambda run, inst, key: {'output': V(VERT, getattr(run.env, a))})(_attr)
DrawEnv.nodes['FlipTangentConstant'] = lambda run, inst, key: {'output': run.uniform(1.0)}
DrawEnv.nodes['FromVertexLocalPosition'] = lambda run, inst, key: {'output': V(VERT, run.env.mesh_pos)}
DrawEnv.nodes['FromVertexLocalUV'] = lambda run, inst, key: {'output': V(VERT, run.env.mesh_uv)}
DrawEnv.nodes['FromVertexUV'] = lambda run, inst, key: {'output': run.read('VertexUV')}
DrawEnv.nodes['FromVertexColor'] = lambda run, inst, key: {'output': run.read('VertexColor')}
DrawEnv.nodes['FromVertexNormal'] = lambda run, inst, key: {'output': run.read('VertexNormal')}
DrawEnv.nodes['FromVertexFade'] = lambda run, inst, key: {'out_fade': run.read('OutputVertexFade')}


@draw_node('OutPixelColor')
def _pixel_color(run, inst, key):
    """Готовый цвет точки: граф посчитал свет сам."""
    run.state['PixelColor'] = run.arg(inst, key, 'pixel_color', 4)
    return {'connection': run.uniform(0.0)}


@draw_node('SampleAlbedoTexture')
def _own_albedo(run, inst, key):
    """Цвет материала самого тела — проходу поверх него, который наследует этот материал. Непрозрачность у сплошного тела полная:
    в четвёртом канале его картинки лежит блик."""
    uv, own = run.arg(inst, key, 'uv', 2), run.env.own or {}
    v = G._look(run, run.env.texture(own['colour'], True) if own.get('colour') else None, uv.a, uv.d)
    a = v.a[:, 3:4] if own.get('cut') else v.a[:, 3:4] * 0 + 1
    return {'rgba': V(v.d, np.concatenate([v.a[:, :3], a], 1)), 'metallic': run.uniform(0.0), 'spec_color': run.uniform([0.04] * 3)}


@draw_node('SampleNormalTexture')
def _own_normal(run, inst, key):
    """Рельеф, гладкость и затенение материала самого тела — тому же проходу."""
    uv, own = run.arg(inst, key, 'uv', 2), run.env.own or {}
    if not own.get('normal'):
        return {'x': run.uniform(0.5), 'y': run.uniform(0.5), 'glossiness': run.uniform(0.3), 'ambient_occlusion': run.uniform(1.0)}
    v = G._look(run, run.env.texture(own['normal'], False), uv.a, uv.d)
    return {k: V(v.d, v.a[:, i:i + 1]) for i, k in enumerate(('x', 'y', 'ambient_occlusion', 'glossiness'))}


@draw_node('AddAmbientLighting')
def _ambient(run, inst, key):
    """Ровная прибавка света к своему цвету: слабое свечение."""
    colour = run.arg(inst, key, 'in_albedo', 4)
    k = np.array([(inst.param(key)[0].get('value') or [0.0] * 4)[:3]], run.dtype)
    d, (a, was) = run.same(colour, run.read('EmissiveColor'))
    run.state['EmissiveColor'] = V(d, G._wide(was, 3) + G._wide(a, 4)[:, :3] * k)
    return {'out_albedo': colour}


@draw_node('WorldspaceMotionBlur')
def _smear(run, inst, key):
    """Уже нарисованное непрозрачное, смазанное вдоль вектора: начало пути весит больше конца. Игра берёт несколько
    шагов со случайным сдвигом и сглаживает их между кадрами — здесь шагов больше, без случайности."""
    d, (pos, way) = run.same(run.arg(inst, key, 'world_pos', 3), run.arg(inst, key, 'world_blur_vec', 3))
    camera, n = run.env.camera, max(len(pos), len(way))
    flat = camera.picture
    side, total, weight = int(round(math.sqrt(len(flat)))), 0.0, 0.0
    pos, way = G._full(pos, n), np.nan_to_num(G._full(way, n))

    def seen(r):
        at = camera.screen(pos + way * r, side)
        u, v = (np.clip(at[:, k] - 0.5, 0, side - 1.001) for k in (0, 1))
        a, b = u.astype(np.int64), v.astype(np.int64)
        fu, fv, q = (u - a)[:, None], (v - b)[:, None], b * side + a
        return (flat[q] * (1 - fu) + flat[q + 1] * fu) * (1 - fv) + (flat[q + side] * (1 - fu) + flat[q + side + 1] * fu) * fv
    if run.env.blow:
        white, run.env.spare = _blow(seen, max(int(_first(run.arg(inst, key, 'iterations_count', 1))), 1), run.env.blow)
        return {'blur_color': V(d, white.astype(run.dtype))}
    for i in range(SMEAR):
        r = (i + 0.5) / SMEAR
        total = total + (1 - r) * seen(r)
        weight += 1 - r
    return {'blur_color': V(d, (total / weight).astype(run.dtype))}


def _first(v):
    return float(np.asarray(v.a).reshape(-1)[0])


def _blow(seen, steps, times):
    """Размытие в миг удара. Игра берёт на точку экрана всего steps шагов, сдвинутых узором точек, и раскалённое рассыпается белой
    крупой: на точку кадра таких точек несколько, каждая — не ярче белого. -> (видимый цвет, свет сверх белого)."""
    white = whole = 0.0
    for g in range(GRAINS):
        c = weight = 0.0
        for i in range(steps):
            k = 1.0 - (i + 0.5) / steps
            c, weight = c + k * seen((i + (g + 0.5) / GRAINS) / steps), weight + k
        c = c * (times / weight)
        white, whole = white + np.minimum(c, 1.0), whole + c
    return white / GRAINS, ((whole - white) / GRAINS).astype(np.float32)


@draw_node('ParticleCullingStateBroadcast')
def _culled(run, inst, key):
    return {'out_culled': run.arg(inst, key, 'is_culled', 1), 'out_dyn_culled': run.uniform(0.0)}


@draw_node('Rgb2To6ptWeights')
def _six_weights(run, inst, key):
    """Две картинки дыма — сколько света проходит с шести сторон: справа, сверху, сзади и слева, снизу, спереди."""
    d, (a, b) = run.same(run.arg(inst, key, 'rgb0', 3), run.arg(inst, key, 'rgb1', 3))
    a, b = G._even(G._wide(a, 3), G._wide(b, 3))
    return {'weights_row0': V(d, np.stack([b[:, 2], a[:, 0], a[:, 1]], 1)), 'weights_row1': V(d, np.stack([a[:, 2], b[:, 0], b[:, 1]], 1))}


@draw_node('Compute6ptIrradiance')
def _six_light(run, inst, key):
    e = run.env
    d, (m, p, q) = run.same(run.arg(inst, key, 'fixed_tbn_basis', 9), run.arg(inst, key, 'weights_row0', 3), run.arg(inst, key, 'weights_row1', 3))
    m, p, q = G._even(m, p, q)
    axes = m.reshape(-1, 3, 3)
    side = np.einsum('nij,j->ni', axes, np.asarray(e.camera.sun, run.dtype))        # солнце в осях спрайта
    even = (p + q).mean(1, keepdims=True)
    lit = np.where(side > 0, side * side * p, side * side * q).sum(1, keepdims=True) * (1.0 - EVEN) + even * EVEN
    return {'irradiance': V(d, (lit * SUN + even * SKY[None]).astype(run.dtype) * (e.lit if d == PIX else run.dtype(e.light)))}


@draw_node('FixModelTBN')
def _uv_basis(run, inst, key):
    """Оси развёртки в мире: направления — от сетки, длины — сколько мировых единиц в единице u и v."""
    m = run.lift(run.arg(inst, key, 'model_tbn_basis', 9), PIX)
    su, sv = run.env.stretch(None, None)
    m = G._full(m, len(su)).reshape(-1, 3, 3)
    return {'fixed_tbn_basis': V(PIX, np.concatenate([G.unit(m[:, 0]) * su, G.unit(-m[:, 1]) * sv, m[:, 2]], 1).astype(run.dtype))}


@draw_node('GetScreenspaceTBN')
def _drawn_basis(run, inst, key):
    """Оси развёртки по самому кадру: куда и насколько в мире идут u и v; третья — от поверхности к зрителю."""
    along, across = run.env.axes()
    pos = run.lift(run.arg(inst, key, 'world_pos', 3), PIX)
    n = G.unit(np.cross(along, across))
    n = np.where((n * (np.asarray(run.env.camera.pos, run.dtype) - pos)).sum(1, keepdims=True) < 0, -n, n)
    return {'fixed_tbn_basis': V(PIX, np.concatenate([along, across, n], 1).astype(run.dtype))}


@draw_node('SubsurfaceGlow')
def _inner_glow(run, inst, key):
    """Свет из глубины полупрозрачной части: взгляд преломляется на поверхности и доходит до светящегося слоя на глубине
    glow_depth. Свет слоя гаснет по дороге (absorb), а часть его рассеивает сама толща — своим цветом."""
    names = (('world_pos', 3), ('uv', 2), ('outer_world_normal', 3), ('inner_world_normal', 3), ('diffuse_color', 3), ('absorb', 1),
             ('refraction_index', 1), ('glow_color', 3), ('glow_depth', 1), ('tbn_basis', 9))
    d, got = run.same(*(run.arg(inst, key, n, k) for n, k in names))
    pos, uv, outer, inner, own, absorb, index, light, deep, m = G._even(*(G._wide(a, k) for a, (_n, k) in zip(got, names)))
    ray, n, k = G.unit(pos - np.asarray(run.env.camera.pos, run.dtype)), G.unit(outer), 1.0 / np.maximum(index, 1e-3)
    c = -(ray * n).sum(1, keepdims=True)
    way = k * ray + (k * c - np.sqrt(np.maximum(1.0 - k * k * (1.0 - c * c), 0.0))) * n
    m = m.reshape(-1, 3, 3).astype(float)
    m[np.abs(np.linalg.det(m)) < 1e-9] = np.eye(3)
    along = np.einsum('ni,nij->nj', way.astype(float), np.linalg.inv(m))[:, :2]
    steep = np.abs((way * G.unit(inner)).sum(1, keepdims=True)) + 1e-5
    path = deep / steep
    t = G._look(run, G._texture_param(run, inst, key), (uv + along * path).astype(run.dtype), d).a
    glow = G._wide(t, 4)[:, :3] * light
    q = (steep - 1.0) * absorb * path
    inside = absorb * path * np.where(np.abs(q) < 1e-4, 1.0, np.expm1(q) / np.where(np.abs(q) < 1e-4, 1.0, q)) * np.exp(-path * steep * absorb)
    return {'emission': V(d, (np.clip(inside * own * glow, 0.0, 1.0) + np.clip(np.exp(-path * absorb) * glow, 0.0, 1.0)).astype(run.dtype))}


# ---------- поле: часть графа, которую считают в трёх соседних точках, чтобы узнать наклон

@draw_node('FieldGroup')
def _field_group(run, inst, key):
    """Высота в точке и её наклон по u и v: внутренность группы считается ещё дважды — со сдвигом на eps по u и по v."""
    links = inst.graph.links[key]
    uv, pos = run.arg(inst, key, 'uv', 2), run.arg(inst, key, 'world_pos', 3)
    eps = float(run.arg(inst, key, 'eps', 1).a.flat[0]) or 1e-3
    eps = max(eps, 1e-3)
    d, (u, p) = run.same(uv, pos)
    u, p = G._even(u, p)
    basis = run.lift(run.arg(inst, key, 'model_tbn_basis', 9), PIX)
    e = run.env
    su, sv = e.stretch(u, p)                                    # сколько мировых единиц в единице u и v
    basis = G._full(basis, len(u)).reshape(-1, 3, 3)
    tu, tv = G.unit(basis[:, 0]) * su, G.unit(-basis[:, 1]) * sv
    tall = 2.0 / np.maximum(su + sv, 1e-6)
    inside = _inside(inst, key)
    heights, first = [], None
    outer = run.memo
    for o in ((0.0, 0.0), (eps, 0.0), (0.0, eps)):
        run.memo = dict(outer) if first is None else {k: v for k, v in outer.items() if k[1] not in inside or k[0] != inst.order}
        run.field = getattr(run, 'field', {})
        run.field[(inst.order, key)] = {'sample_uv': V(PIX, u + np.array([o], run.dtype)), 'sample_world_pos': V(PIX, p + tu * run.dtype(o[0]) + tv * run.dtype(o[1]))}
        h = 0.0
        if 'uv_height' in links:
            h = h + run.lift(run.gather(inst, links['uv_height'], 1), PIX)
        if 'world_height' in links:
            h = h + run.lift(run.gather(inst, links['world_height'], 1), PIX) * tall
        heights.append(G._full(np.asarray(h, run.dtype).reshape(-1, 1), len(u)))
        if first is None:
            first = {n: run.gather(inst, ls, 4) for n, ls in links.items() if n.startswith('out_')}
    run.memo = outer
    del run.field[(inst.order, key)]
    first['out_field'] = V(PIX, np.concatenate([heights[0], (heights[1] - heights[0]) / eps, (heights[2] - heights[0]) / eps], 1))
    return first


@draw_node('VertexDeform')
def _vertex_deform(run, inst, key):
    """Вершина, которую сдвигает внутренность группы, и её оси: они поворачиваются вслед за соседними точками в eps от неё."""
    at, basis = run.arg(inst, key, 'vertex_world_pos', 3), run.arg(inst, key, 'model_tbn_basis', 9)
    eps = float(run.arg(inst, key, 'in_eps', 1).a.flat[0])
    eps = eps if eps > 0 else 0.1
    inside, outer, spots = _inside(inst, key, ('in_world_pos',), ('out_world_pos',)), run.memo, []
    for o in np.vstack([np.zeros(3), np.eye(3)]) * eps:
        run.memo = {k: v for k, v in outer.items() if k[1] not in inside or k[0] != inst.order}
        run.field[(inst.order, key)] = {'in_world_pos': V(at.d, at.a.astype(float) + o)}
        spots.append(run.gather(inst, inst.graph.links[key]['out_world_pos'], 3))
    run.memo = outer
    del run.field[(inst.order, key)]
    d, (m, *spots) = run.same(basis, *spots)
    m, *spots = G._even(m, *spots)
    lean = np.stack([(s - spots[0]) / eps for s in spots[1:]], 1)                      # строка i — куда уходит шаг по оси i
    flat = np.abs(np.linalg.det(lean)) < 1e-6
    lean[flat] = np.eye(3)
    turned = np.einsum('nij,njk->nik', m.reshape(-1, 3, 3), lean)
    turned[:, 2] = np.einsum('nj,nkj->nk', m.reshape(-1, 3, 3)[:, 2], np.linalg.inv(lean))
    return {'deformed_world_pos': V(d, spots[0].astype(run.dtype)),
            'deformed_tbn_basis': V(d, np.concatenate([G.unit(turned[:, i]) for i in range(3)], 1).astype(run.dtype))}


def _inside(inst, key, moved=('sample_uv', 'sample_world_pos'), ends=('uv_height', 'world_height')):
    """Узлы внутри группы: те, что зависят от точки moved, которую группа двигает; ends — чем группа кончается."""
    known = getattr(inst, 'inside', None)
    if known is None:
        known = inst.inside = {}
    if key not in known:
        g = inst.graph
        out = {}

        def dep(k):
            if k == key:
                return False
            if k not in out:
                out[k] = False
                out[k] = any((s == key and v in moved) or dep(s) for ls in (g.links.get(k) or {}).values() for _w, s, v, _z in ls)
            return out[k]
        for name in ends:
            for _w, s, _v, _z in g.links[key].get(name) or []:
                dep(s)
        known[key] = {k for k, yes in out.items() if yes}
    return known[key]


# ---------- сетки частиц

def mesh_of(data, path=''):
    """Сетка частицы (.fmt): точки, нормали, касательные, развёртка, треугольники; cuts — её куски, если их несколько."""
    old = data[0] < 7
    m = boss_model.fmt_old(data, path) if old else boss_model.fmt_mesh(data, path)
    n = len(m['pos'])
    at = data.find(b'DOLm')
    if at < 0:
        lay, size = {'normal': 12, 'tangent': 16}, 24
    else:
        lay, size = boss_model.layout(struct.unpack_from('<HBHI', data, at + 4)[3])
    raw = np.frombuffer(data, np.uint8, n * size, m['end'] - n * size).reshape(n, size)

    def small(name):                                            # у старых сеток байт 0…255, у новых — со знаком
        b = raw[:, lay[name]:lay[name] + 4] if name in lay else None
        return None if b is None else b / 127.5 - 1.0 if at < 0 else b.copy().view(np.int8) / 127.0
    nrm, tan = small('normal'), small('tangent')
    if nrm is None or np.linalg.norm(nrm[:, :3], axis=1).mean() < 0.5:
        p, t = m['pos'], m['tri']
        nrm = np.zeros((n, 3))
        for i in range(3):
            np.add.at(nrm, t[:, i], np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]))
    nrm = G.unit(nrm[:, :3])
    if tan is None:
        tan = np.tile([1.0, 0, 0, 1], (n, 1))
    tan = np.concatenate([G.unit(tan[:, :3]), np.where(tan[:, 3:] < 0, -1.0, 1.0)], 1)
    cuts = groups = None
    if len(m['ranges']) > 1:
        cuts = []
        for first, number in m['ranges']:
            t = m['tri'][first // 3:(first + number) // 3]
            v, back = np.unique(t, return_inverse=True)
            cuts.append((v, back.reshape(-1, 3)))
        ends = np.array([(m['pos'][v].min(0), m['pos'][v].max(0)) for v, _t in cuts], float)
        groups = ends.mean(1), np.maximum(ends[:, 1] - ends[:, 0], 0.01) * 0.01      # место и размер куска в целой сетке
    out = {'pos': m['pos'], 'uv': m['uv'], 'tri': m['tri'], 'nrm': nrm, 'tan': tan, 'cuts': cuts, 'groups': groups}
    return rounder(rounder(out)) if is_disc(out) else out


def is_disc(m):
    """Плоский диск или кольцо: все точки на немногих окружностях вокруг середины."""
    p, uv = np.asarray(m['pos'], float), np.asarray(m['uv'], float)
    r = np.linalg.norm(p[:, :2], axis=1)
    top = r.max() if len(r) else 0.0
    if m['cuts'] is not None or top <= 0 or np.abs(p[:, 2]).max() > top * 1e-3 or len(m['tri']) < 24:
        return False
    edge = r > top * 0.98
    flat = np.abs(np.linalg.norm(uv[edge] - 0.5, axis=1) - 0.5).max() < 0.03           # развёртка — тот же круг
    return bool(flat and len(np.unique(np.round(r / top, 2))) <= 8)


def rounder(m):
    """Тот же диск с вдвое более частым краем: у сеток игры край из прямых, на неподвижном крупном кадре видны углы."""
    tri = np.asarray(m['tri'], np.int64)
    e = np.sort(np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1)
    e, back = np.unique(e, axis=0, return_inverse=True)
    n, k = len(m['pos']), len(tri)
    a, b, c = (back.reshape(3, k) + n)

    def middle(v, at):
        x, y = np.asarray(v, float)[e[:, 0]] - at, np.asarray(v, float)[e[:, 1]] - at
        rx, ry, mid = np.linalg.norm(x, axis=1), np.linalg.norm(y, axis=1), (x + y) / 2
        long, near = np.linalg.norm(mid, axis=1), (x * y).sum(1) > 0.5 * rx * ry
        keep = near & (long > 1e-9) & (np.minimum(rx, ry) > 1e-6)
        mid[keep] *= ((rx + ry) / 2 / np.maximum(long, 1e-9))[keep, None]
        return np.concatenate([np.asarray(v, float), mid + at])
    nrm, tan = np.asarray(m['nrm'], float), np.asarray(m['tan'], float)
    turn = (tan[e[:, 0], :3] + tan[e[:, 1], :3]) / 2
    turn = np.where(np.linalg.norm(turn, axis=1)[:, None] < 1e-6, tan[e[:, 0], :3], turn)
    return {'pos': middle(m['pos'], np.zeros(3)), 'uv': middle(m['uv'], np.full(2, 0.5)), 'cuts': None,
            'nrm': np.concatenate([nrm, G.unit(nrm[e[:, 0]] + nrm[e[:, 1]])]), 'tan': np.concatenate([tan, np.concatenate([G.unit(turn), tan[e[:, 0], 3:]], 1)]),
            'tri': np.concatenate([np.stack(t, 1) for t in ((tri[:, 0], a, c), (tri[:, 1], b, a), (tri[:, 2], c, b), (a, b, c))])}


# ---------- проход рисования

SIDE = 10.0                                     # сторона спрайта при размере 1; в файлах этого числа нет — снято с записи боя: клуб пыли размера 45 шире двух метров
CARD = {'pos': np.array([[-0.5, 0.5, 0], [0.5, 0.5, 0], [0.5, -0.5, 0], [-0.5, -0.5, 0]]), 'uv': np.array([[0.0, 1], [1, 1], [1, 0], [0, 0]]),
        'tri': np.array([[0, 1, 2], [0, 2, 3]]), 'nrm': np.tile([0.0, 0, -1], (4, 1)), 'tan': np.tile([1.0, 0, 0, 1], (4, 1)), 'cuts': None}
QUAD = dict(CARD, pos=CARD['pos'] * SIDE)       # CARD — спрайт частиц прежнего формата: у них размер — сторона целиком
FACING = {'Camera': 'face_camera', 'Velocity_Camera': 'face_velocity_camera', 'Camera_Velocity': 'face_old_camera_velocity', 'Camera_Fixed': 'face_camera_fixed',
          'Along_Camera': 'face_along_camera', 'Camera_Along': 'face_camera_along', 'Along_Fixed': 'face_along_fixed', 'Velocity': 'face_velocity', 'Z': 'face_z'}
PLACED = ('Velocity_Camera', 'Camera_Velocity', 'Along_Camera', 'Camera_Along')     # эти графы сами ставят вершины: render_transform после них не нужен
FACES = ('Along', 'Camera_Z', 'Velocity_Fixed', 'X', 'X_Fixed', 'Y', 'Y_Fixed', 'Z_Along', 'Z_Camera', 'Z_Fixed', 'Z_Velocity',
         'Old_Along_Camera', 'Old_Camera_Along', 'Old_Camera_Velocity', 'Old_Velocity_Camera')      # разобраны с recipe 3: у движка на каждый — свой граф face_…


def face_graph(lib, face):
    """(граф поворота частицы, ставит ли он вершины сам); None — такого поворота нет или он не разобран."""
    if face in FACING:
        return FACING[face], face in PLACED
    if lib.recipe < 3 or face not in FACES:
        return None
    name = 'face_' + face.lower()
    return name, any(k[0] == 'VertexPosition' for ks in lib.graph(lib.ENGINE + name + '.fxgraph').writes.values() for k in ks)


BROAD = 60.0                                    # прозрачная частица шире этого рисуется без удвоения кадра
GRAIN = 0.6                                     # …если соседние точки похожи: крупинкам земли точка кадра велика, они станут чёрными квадратами
ORDER = 5                                       # слой прохода, который его не называет (effect_order: 0 — пол … 6 — поверх всего)


class Pass:
    """Один материал рисования испускателя (render_passes)."""

    body = False                                               # часть самого босса, которая уже на кадре (Glow)
    slack = 0.35                                               # насколько точка может лежать за тем, что в кадре, и ещё быть видна
    flat = False
    cloud = True                                               # широкое и мягкое считается в размере самой петли (_cover)
    fines = True                                               # …а тонкое вырезанное — чаще точек кадра
    veined = False                                             # …и камень со светящимися прожилками тоже (_modes)
    bends = False                                              # искажает картинку, а не ложится на неё
    smears = False                                             # размывает всё непрозрачное в миг удара — раньше прозрачных слоёв
    instant = True                                             # …и таким может быть (_modes)
    lift = 0.0                                                 # на сколько вещь на полу приподнята только ради мягких краёв (Show.old)
    cull = False                                               # изнанку сеток игра не рисует: у её полых сеток обе стороны — отдельные треугольники
    gain = 1.0                                                 # доля свечения материала (effects.glow правила)
    facing = False                                             # спрайт повёрнут к камере
    toward = 0.0                                               # на сколько материал приближает свою глубину к камере (граф ZBias)

    def __init__(self, lib, em, pas, mesh):
        self.mesh = mesh or QUAD
        self.path = pas['render_material']
        self.gain = lib.gain.get((self.path, ''), 1.0)
        g = int(em.get('group_size') or 1)
        face = str(pas.get('face_lock') or 'None')
        turn = face_graph(lib, face)
        self.facing = turn is not None and 'Camera' in face               # остальные повороты кладут спрайт на землю или вдоль пути
        if turn is None and face != 'None':
            lib.skipped[(self.path, 'face_lock ' + face)] = 1       # такой поворот ещё не разобран: спрайт останется, как родился
        self.parts = bool(pas.get('vertex_groups')) and self.mesh.get('cuts') is not None
        names = ['render_vertex_group' if self.parts else 'render_mesh' if mesh else 'render_default'] + (['render_group_%d' % g] if g > 1 else [])
        names += [turn[0]] if turn else []
        names += ['render_transform'] if not (turn and turn[1]) else []
        self.insts = lib.engine(*names) + lib.material(self.path)
        self.lib, self.group, self.cull = lib, g, mesh is not None
        self._modes()

    def _modes(self):
        self.mode, self.lit, self.cut, self.order = 'Opaque', True, None, ORDER
        for i in self.insts:
            m = i.graph.meta
            self.mode = m.get('overriden_blend_mode') or m.get('overridden_blend_mode') or self.mode
            self.lit = self.lit and not m.get('lighting_disabled')
            self.cull = self.cull and (m.get('render_state_overwrite') or {}).get('cull_mode') != 'none'
            self.cut = m['alphatest_threshold'] if 'alphatest_threshold' in m else self.cut
            self.order = m.get('effect_order', self.order)
            self.meta = m
        self.earth = any(k[0].startswith('SampleTileGroundTexture') for i in self.insts for k in i.graph.nodes)     # цвет берёт у самого пола
        self.toward = sum(self._bias(i) for i in self.insts)
        nodes = {k[0] for i in self.insts for k in i.graph.nodes}
        self.veined = self.mode.startswith('AlphaTest') and not self.earth and nodes >= VEINS
        self.turf = False
        self.smears = self.instant and self.mode == 'GBufferSurfaces' and 'WorldspaceMotionBlur' in nodes and self.lib.recipe > 1
        if self.smears:
            self.mode, self.order, self.cloud, self.fines = 'AlphaBlend', FIRST, False, False
        self.bends = self.mode == 'Shimmer'                                 # не цвет, а куда сдвинуть готовую картинку
        self.cull = self.cull and not self.bends                            # у волны — обе стороны: по записи боя она вдвое сильнее, чем с одной лицевой

    def _bias(self, inst):
        """Граф ZBias пишет глубину точки, сдвинутой к камере на DepthChange сотен: пол и тело режут такую частицу позже, чем она до
        них дошла, — к этому месту она успевает растаять. У метки на земле та же величина зовётся «- Z Bias» (recipe 2). О другом
        графе со своей глубиной скажет пропуск."""
        if not any(k[0] == 'OutCustomDepth' for k in inst.graph.nodes):
            return 0.0
        names = ('DepthChange', '- Z Bias') if self.lib.recipe > 1 else ('DepthChange',)
        own = [inst.param(k)[0].get('value') or 0.0 for k, n in inst.graph.nodes.items() if n.get('custom_parameter') in names]
        if len(own) != 1:
            self.lib.skipped[(inst.graph.path, 'OutCustomDepth')] = 1
            return 0.0
        return 100.0 * float(own[0])

    def slant(self, camera):
        """Во сколько раз пол за точкой прохода у камеры игры ближе, чем у этой: у спрайтов, повёрнутых к камере, — Camera.lean."""
        return camera.lean if self.facing else 1.0

    def air(self):
        """Доля света съёмки, которая достаётся проходу: сеткам — весь; тому, что летит в воздухе — пыли, брызгам, лентам и
        хвостам снарядов, — и свечению — как в игре."""
        if self.path in self.lib.shade:                         # правило связки: столько света видно на записи боя
            return self.lib.shade[self.path]
        if self.mode.startswith('Opaque') or self.mode.startswith('AlphaTest') and self.mesh is not QUAD and self.mesh is not CARD:
            return 1.0
        return HAZE * (ADDED if self.mode == 'Additive' else 1.0)

    def solid(self):
        """Непрозрачная сетка со своей глубиной. Способы с порогом (AlphaTest…) кладутся слоями: точка есть целиком или её нет."""
        return self.mode in ('Opaque', 'OpaqueNoShadow', 'OpaqueShadowOnly')

    def shade(self, em, snap, camera, side, scene, light, textures, room=ROOM):
        """Точки кадра этого прохода: {pix, z, rgb, a, add} — цвет линейный, уже умноженный на непрозрачность; scene —
        глубина того, что уже в кадре."""
        env = DrawEnv(textures, camera, self.lib.above)
        for k in ('group', 'seed', 'synced', 'duration', 'life', 'burst', 'reverse', 'groups'):
            setattr(env, k, getattr(em, k))
        env.new, env.light, env.emitting = False, light * self.air(), snap['emitting']
        env.count, env.total, env.numbers, env.stored = len(snap['index']), snap['total'], snap['index'], snap['data']
        env.t0, env.t1, env.time, env.place, env.was = snap['t0'], snap['t1'], snap['time'], snap['place'], snap['place']
        env.origin, env.dt = tuple(snap['place'].pos), 1 / 60.0
        m = self.mesh
        if self.mode == 'GBufferSurfaces':
            return None                                        # размывает рисунок земли до света — у пола съёмки его нет
        env.blow = float(self.lib.bright.get(self.path, 1.0)) if self.smears else 0.0
        if self.parts:
            cuts = m['cuts']
            who = (snap['index'] % env.group if env.group > 1 else snap['index']) % len(cuts)
            verts, tris, owner, off = [], [], [], 0
            for i, c in enumerate(who):
                vi, ti = cuts[c]
                verts.append(vi)
                tris.append(ti + off)
                owner.append(np.full(len(vi), i))
                off += len(vi)
            vi, tri, owner = np.concatenate(verts), np.concatenate(tris), np.concatenate(owner)
            env.mesh_part = who[owner][:, None]
        else:
            n, k = env.count, len(m['pos'])
            vi = np.tile(np.arange(k), n)
            tri = (m['tri'][None] + (np.arange(n) * k)[:, None, None]).reshape(-1, 3)
            owner = np.repeat(np.arange(n), k)
        env.mesh_pos = np.concatenate([m['pos'][vi], np.ones((len(vi), 1))], 1)
        env.mesh_uv, env.mesh_nrm, env.mesh_tan = m['uv'][vi], m['nrm'][vi], m['tan'][vi]
        env.part_of = {VERT: owner}
        run = G.Run(self.lib, [i for i in self.insts], {}, env)
        run.phase = VERT
        run.stages(G.VERTEX_STAGES)
        full = lambda name, k: G._full(G._wide(run.lift(run.read(name), VERT), k), len(vi))
        hidden = (full('ParticlesRender::VertexParticlePhase', 1)[:, 0] < 0) | G._yes(full('ParticlesRender::VertexParticleHidden', 1)[:, 0])
        return self._cover(run, env, full, tri, owner, hidden, camera, side, scene, light, room)

    def _cover(self, run, env, full, tri, owner, hidden, camera, side, scene, light, room=ROOM):
        """Точки кадра сетки, чьи вершины уже посчитаны."""
        pos = full('VertexPosition', 3).astype(float)
        scr = camera.screen(pos, side)
        ok = ~(hidden[tri].any(1)) & (scr[tri, 2] > camera.dist * 0.01).all(1) & np.isfinite(scr[tri]).all((1, 2)) & (np.abs(scr[tri, :2]) < side * 40).all((1, 2))
        tri = tri[ok]
        if self.cull:
            a, b, c = (pos[tri[:, k], :3] for k in range(3))
            tri = tri[(np.cross(b - a, c - a) * (np.asarray(camera.pos, float) - a)).sum(1) > 0]
        if not len(tri):
            return None
        self.flat = bool((pos[tri, 2] > -LOW - self.lift).all())           # лежит на полу целиком — не брызги, что до него долетели
        state = dict(run.state), dict(run.memo), dict(run.held)
        if side % 2 == 0 and self.cloud and not self.bends and not self.body and not self.mode.startswith(('Opaque', 'AlphaTest')) and self._wide(scr, tri, owner) > BROAD:
            out, grain = self._points(run, env, full, pos, scr, tri, owner, camera, side, True, scene, light, room)
            if grain <= GRAIN and (out is None or self._lines(out, side) <= LINES / 2):       # точка здесь — квадрат два на два
                return out
            run.state, run.memo, run.held = (dict(x) for x in state)
        out, k = self._points(run, env, full, pos, scr, tri, owner, camera, side, False, scene, light, room, True)[0], 1
        number = 0 if out is None else len(out['pix'])
        fines = self.fines and not self.bends and not self.body and not self.solid() and (self.mode.startswith('AlphaTest') or self._long(scr, tri, owner) > LONG)
        while out is not None and fines and k < FINEST and number * (2 * k) ** 2 < MOST and (self.veined or self._thin(out, side * k)):
            shown = self._shown(out, side * k, k)
            k *= 2
            run.state, run.memo, run.held = (dict(x) for x in state)
            out = self._points(run, env, full, pos, scr * [k, k, 1.0], tri, owner, camera, side * k, False, Closer(scene, side, k), light, room, True, shown)[0]
        if k == 1 or out is None:
            return out and {name: v for name, v in out.items() if name != 'who'}
        return self._sieved(out, side, k)

    @staticmethod
    def _long(scr, tri, owner):
        """Самая длинная из частиц, точек кадра."""
        v = np.unique(tri)
        who, xy = owner[v], scr[v, :2]
        low, high = (np.full((who.max() + 1, 2), x) for x in (np.inf, -np.inf))
        np.minimum.at(low, who, xy)
        np.maximum.at(high, who, xy)
        return float((high - low)[np.isfinite(low[:, 0])].max())

    def _shown(self, f, side, k):
        """Где сетке, которая вдвое чаще этой (side), есть что рисовать; None — считать её всю. Видно то, что кладёт в кадр хоть
        миллиардную долю: у молний свет возведён в большую степень, и рядом с такой точкой лежит яркая линия. Линию у́же точки сетка
        кадра теряет целиком, поэтому по ней самой ищется только то, что видно непрозрачностью."""
        if self.mode.startswith('AlphaTest') or k == 1 and self.mode not in BY_ALPHA:
            return None
        light = (f['rgb'] + f['glow']).max(1)
        seen = f['a'] * light if self.mode == 'Additive' else np.maximum(f['a'], light) if self.mode in OWN else f['a']
        return Shown(f['who'], f['pix'], seen > 0, side, 1 if self.mode in BY_ALPHA else 2)

    def _thin(self, f, side):
        """Тоньше ли двух точек то, что нарисовано: у молнии с краю почти каждая её точка, и на такой сетке она рвётся в пунктир. Игра
        сглаживает это между кадрами."""
        if self.mode.startswith('AlphaTest') and not (f['a'] >= self.least()).any():
            return float(f['a'].max(initial=0.0)) >= self.least() / 2
        return self._lines(f, side) > LINES

    def _lines(self, f, side):
        """_ripple картинки, а у смешанного по непрозрачности слоя (recipe 2) — и его раскалённого: широкая трубка луча видна вся, а
        светится в ней нить у́же точки — по одной непрозрачности её тонкости не заметно, и нить рвалась в пунктир."""
        most = self._ripple(f, side)
        if self.lib.recipe > 1 and self.mode == 'AlphaBlend' and len(f['pix']):
            hot = f['a'] * (f['rgb'] + f['glow']).max(1)
            if hot.max() > 1.0:
                most = max(most, self._ripple(f, side, hot))
        return most

    def _ripple(self, f, side, seen=None):
        """Насколько соседние точки картинки этого прохода разнятся против того, как светят сами: у линии в одну точку — вдвое сильнее их."""
        tested = self.mode.startswith('AlphaTest')
        light = (f['rgb'] + f['glow']).max(1)
        if seen is None:
            seen = (f['a'] >= self.least()).astype(np.float32) if tested else f['a'] * light if self.mode == 'Additive' else np.maximum(f['a'], light) if self.mode in OWN else f['a']
        y, x = f['pix'] // side, f['pix'] % side
        y, x = y - y.min() + 1, x - x.min() + 1                # с пустым краем вокруг: линия в одну точку видна с обеих сторон
        wide, tall = int(x.max()) + 2, int(y.max()) + 2
        image = np.bincount(y * wide + x, seen, wide * tall).reshape(tall, wide)
        image = np.minimum(image, 1.0) if tested else image
        return float(max(np.abs(np.diff(image, axis=0)).sum(), np.abs(np.diff(image, axis=1)).sum()) / max(image.sum(), 1e-9))

    def least(self):
        """С какой непрозрачности точка вырезанного рисунка есть."""
        return (TEST if self.cut is None else self.cut) / 255.0

    def _sieved(self, f, side, k):
        """Точки сетки, которая в k раз чаще, — на сетке кадра. Вырезанное: в каждой частой точке — ближняя из тех, что есть, а part —
        какую долю точки кадра они заняли; цвет уже умножен на неё. Остальное сводится по частицам: непрозрачность — средняя, цвет —
        средний по ней."""
        wide, tested = side * k, self.mode.startswith('AlphaTest')
        on = np.flatnonzero(f['a'] >= self.least()) if tested else np.arange(len(f['pix']))
        if tested:
            on = on[np.lexsort((f['z'][on], f['pix'][on]))]
            q = f['pix'][on]
            on = on[np.concatenate([[True], q[1:] != q[:-1]])] if len(q) else on
        q = f['pix'][on]
        own = tested or self.mode in OWN
        dim, more = self._clipped(f, on, side, k, own)
        q = q // wide // k * side + q % wide // k
        key = q if tested else f['who'][on].astype(np.int64) * (side * side) + q
        _, first, at = np.unique(key, return_index=True, return_inverse=True)
        number = np.bincount(at, None, len(first)).astype(np.float32)
        total = lambda v: np.bincount(at, v, len(first)).astype(np.float32)
        out = {'pix': q[first], 'z': total(f['z'][on]) / number, 'front': total(f['front'][on]) / number}
        if more is not None:
            out['extra'] = np.stack([total(more[:, i]) for i in range(3)], 1) / np.float32(k * k)
        if own:
            colour = lambda c: np.stack([total(c[on, i] * dim[:, i]) for i in range(3)], 1) / np.float32(k * k)
            share = {'a': np.ones_like(number), 'part': number / np.float32(k * k)} if tested else {'a': total(f['a'][on]) / np.float32(k * k)}
            return dict(out, rgb=colour(f['rgb']), glow=colour(f['glow']), **share)
        a = total(f['a'][on])
        colour = lambda c: np.stack([total(c[on, i] * f['a'][on] * dim[:, i]) for i in range(3)], 1) / np.maximum(a, 1e-6)[:, None]
        return dict(out, rgb=colour(f['rgb']), glow=colour(f['glow']), a=np.minimum(a / np.float32(k * k), 1.0))

    def _clipped(self, f, on, side, k, own):
        """Точка экрана не ярче белого, а экран игры мельче нашего кадра в SCREEN раз: линия в четверть точки, сведённая до обрезки, вышла бы
        сплошной белой. -> (во сколько раз убавить цвет каждой частой точки, свет сверх белого — он виден только сиянием, или None)."""
        c = (f['rgb'][on] + f['glow'][on]) * (1.0 if own else f['a'][on][:, None])
        if not len(c) or c.max() <= 1.0 or self.mode in DARKENS:
            return np.ones_like(c), None
        wide, m = side * k, max(k // SCREEN, 1)
        q = f['pix'][on]
        q = q // wide // m * (wide // m) + q % wide // m
        _, at = np.unique(q if own and self.mode.startswith('AlphaTest') else f['who'][on].astype(np.int64) * (wide * wide) + q, return_inverse=True)
        cell = np.stack([np.bincount(at, c[:, i]) for i in range(3)], 1) / (m * m)
        dim = (np.minimum(cell, 1.0) / np.maximum(cell, 1e-9))[at].astype(np.float32)
        return dim, c * (1.0 - dim)

    def _points(self, run, env, full, pos, scr, tri, owner, camera, side, coarse, scene, light, room, whose=False, shown=None):
        """Точки кадра -> (что положить, зернистость: насколько непрозрачность соседних точек разнится против неё самой). whose — ещё и
        чьи они: номер частицы."""
        fine, self.rough = side, [0.0, 0.0]
        if coarse:
            side = side // 2                                   # клубы и пыль — в размере самой петли: крупнее в них ничего не прибавится
            scr = scr * [0.5, 0.5, 1.0]
            scene = scene.reshape(side, 2, side, 2).max((1, 3)).ravel()
        T, P, W = raster(scr[:, :2], tri, side, shown=shown, owner=owner)
        if not len(T):
            return None, 0.0
        at = tri[T]
        W = W / scr[at, 2].astype(np.float32)
        z = 1.0 / np.maximum(W.sum(1), 1e-12)
        W *= z[:, None]
        deep, front = (pos[at, 2] * W).sum(1), z              # высота точки: ниже пола не видно
        if self.toward:                                        # заслоняет её то, что ближе не самой точки, а записанной глубины
            part = np.minimum(self.toward / self.slant(camera) / (z * camera.ray_length(P, side)), 1.0)
            front, deep = z * (1.0 - part), deep + (camera.pos[2] - deep) * part
        keep = (front < scene[P] * (1 + 1e-6) + self.slack) & (deep < 0.6)
        T, P, W, z, front = T[keep], P[keep], W[keep], z[keep], front[keep]
        if not len(T):
            return None, 0.0
        out = []
        who = owner[tri[T, 0]]
        order = np.argsort(who, kind='stable') if self.parts is False and (np.diff(who) < 0).any() else None
        if order is not None:
            T, P, W, z, who, front = T[order], P[order], W[order], z[order], who[order], front[order]
        heavy = None if shown is None else shown.weights(who, P)
        base = dict(run.state), dict(run.memo), dict(run.held)
        edges = [0]
        while edges[-1] < len(T):                              # большие облака — по частям, частицу не режем
            e = min(edges[-1] + room, len(T))
            if e < len(T):
                b = np.searchsorted(who, who[e - 1])
                e = int(b) if b > edges[-1] else int(np.searchsorted(who, who[e - 1], side='right'))
            edges.append(e)
        for a, b in zip(edges, edges[1:]):
            run.state, run.memo, run.held = dict(base[0]), dict(base[1]), dict(base[2])
            run.phase, run.dtype = VERT, np.float64
            env.heavy = None if heavy is None else heavy[a:b]
            o = self._pixels(run, env, camera, side, scene, light, pos, tri, T[a:b], P[a:b], W[a:b], z[a:b], who[a:b], full)
            out.append(o and dict(o, front=front[a:b].astype(np.float32), **({'who': who[a:b]} if whose else {})))
        out = [o for o in out if o is not None]
        out = {k: np.concatenate([o[k] for o in out]) for k in out[0]} if out else None
        if out and side != fine:
            y, x = out['pix'] // side * 2, out['pix'] % side * 2
            out = {k: np.tile(v, (4,) + (1,) * (v.ndim - 1)) for k, v in out.items()}
            out['pix'] = np.concatenate([(y + b) * fine + x + a for b in (0, 1) for a in (0, 1)])
        return out, self.rough[0] / max(self.rough[1], 1e-9)

    @staticmethod
    def _wide(scr, tri, owner):
        """Поперечник частицы в точках кадра — средний по частицам."""
        p, q = scr[tri[:, 1], :2] - scr[tri[:, 0], :2], scr[tri[:, 2], :2] - scr[tri[:, 0], :2]
        a = np.abs(p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]) / 2
        whole = np.bincount(owner[tri[:, 0]], a)
        whole = whole[whole > 0]
        return math.sqrt(float((whole * whole).sum() / whole.sum())) if len(whole) else 0.0

    def _pixels(self, run, env, camera, side, scene, light, pos, tri, T, P, W, z, who, full):
        env.mode = None if self.body else self.mode            # графы спрашивают: где цвет уже умножен, гаснет и он сам
        env.corners, env.weights, env.pixel, env.scene = [np.take(tri[:, i], T) for i in range(3)], W, P, scene
        env.part_of[PIX] = who
        env.rays = camera.ray_length(P, side).astype(np.float32)
        env.lit = np.float32(light * self.air()) * (np.float32(1.0) if self.air() == 1.0 else camera.bright(P, z, side))
        key = T * (side * side) + P
        right = np.flatnonzero((np.diff(key) == 1) & (np.mod(P[:-1], side) < side - 1)) if len(P) > 1 else np.zeros(0, np.int64)
        j = np.minimum(np.searchsorted(key, key + side), len(key) - 1)
        down = np.flatnonzero(key[j] == key + side)
        env.near = ((right, right + 1), (down, j[down]))
        normal, tangent = G.unit(full('VertexNormal', 3)), full('VertexTangent', 4)
        bi = G.unit(np.cross(normal, tangent[:, :3])) * np.where(tangent[:, 3:] < 0, -1.0, 1.0)
        uv = full('VertexUV', 2)
        env.stretch = lambda u, p: self._stretch(pos, uv, tri, T)
        env.axes = lambda: tuple(v[T].astype(np.float32) for v in self._ways(pos, uv, tri))
        env.lean, env.toward = self.slant(camera), self.toward
        if self.mode.startswith('DownScaled'):
            env.keen = max(SHARP, math.log2(SMALL * side / (2 * HALF * float(z.mean()))))
        if self.bends or isinstance(self, Ribbon):
            env.slope, env.plain = self._slope(camera.screen(pos, side), uv, tri, T), env.interpolate(uv)
        if self.bends:                                         # сдвиги не сводятся, как цвет: рисунок искажения — такой, как на экране игры
            env.keen = math.log2(FINE) if isinstance(self, Ribbon) else 0.0
        world = env.interpolate(pos)
        nrm = G.unit(env.interpolate(normal)).astype(np.float32)
        look = np.asarray(camera.pos, np.float32) - world
        if self.earth and self.lib.over is not None:           # цвет земли берёт у пола под собой: вздыбленный или обожжённый, он остаётся этим полом
            env.soil = self._soil(camera, P, side, look, env.lit)
        if not self.cull:                                      # видна и изнанка: свет ложится на ту сторону, что к камере
            nrm = np.where((nrm * look).sum(1, keepdims=True) < 0, -nrm, nrm)
        basis = np.concatenate([G.unit(env.interpolate(tangent[:, :3])), G.unit(env.interpolate(bi)), nrm], 1).astype(np.float32)
        run.pixels()
        st = run.state
        self._varyings(st)
        st['WorldPos'], st['WorldNormal'], st['TbnBasis'] = V(PIX, world), V(PIX, nrm), V(PIX, basis)
        if self.path in self.lib.away:                         # графы считают от начала карты: арена от него далеко, вверх по экрану
            by = G.unit(camera.forward[None] * [1.0, 1.0, 0.0])[0] * self.lib.away[self.path]
            env.camera, env.origin = camera.moved(by), tuple(np.asarray(env.origin, float) + by)
            st['WorldPos'] = V(PIX, (world + by).astype(np.float32))
        st['UV'] = V(PIX, env.interpolate(uv).astype(np.float32))
        st['TbnNormal'] = V(UNI, np.array([[0.0, 0.0, 1.0]], np.float32))
        st['AlbedoColor'] = V(UNI, np.array([[1.0, 1.0, 1.0, 1.0]], np.float32))
        flat = st['TbnNormal']
        used = {s for i in run.insts if not i.dead for s in (*i.graph.reads, *i.graph.writes)}
        for s in G.PIXEL_STAGES:
            if s == 'PreLighting_Init' and st['TbnNormal'] is not flat:
                st['WorldNormal'] = V(PIX, G.unit(G.by_matrix(*G._even(run.lift(st['TbnNormal'], PIX), run.lift(st['TbnBasis'], PIX)))).astype(np.float32))
            if s in used:
                run.stage(s)
            if s == 'Texturing_Init':
                plain = st['AlbedoColor']                      # цвет самой текстуры — до правок материала
        n = len(P)
        get = lambda name, k: G._full(G._wide(run.lift(run.read(name), PIX), k), n).astype(np.float32)
        albedo = get('AlbedoColor', 4)
        if self.bends:
            own = 'BlurOffset' in st or 'ShimmerOffset' in st  # иначе сдвиг лежит в самом цвете: плюс и минус порознь
            move = np.concatenate([get('ShimmerOffset', 2), get('BlurOffset', 2)] if own else [albedo[:, :2] - albedo[:, 2:], albedo[:, :2] * 0], 1)
            return {'pix': P, 'z': z.astype(np.float32), 'move': np.nan_to_num(move)}
        # движок отбрасывает такие точки ещё до света (AlphaTestClipping): у погашенного куска молнии свечение материала полное
        gone = np.nan_to_num(albedo[:, 3]) < LEAST.get(self.mode, -0.001) if self.mode in OWN else None
        alpha = np.clip(np.nan_to_num(albedo[:, 3]), 0.0, 1.0)
        albedo = np.maximum(np.nan_to_num(albedo[:, :3]), 0.0)
        glow = np.maximum(np.nan_to_num(get('EmissiveColor', 3)), 0.0)
        if self.body:                                          # свет — сверх кадра; где материал свой цвет убрал, темнеет и кадр
            was = np.nan_to_num(G._full(G._wide(run.lift(plain, PIX), 4), n)[:, :3]).max(1)
            on = (alpha >= self.holes).astype(np.float32)
            # цвет, перенесённый в подповерхностный слой (SSS3Add), — всё ещё цвет тела: кадр под ним не темнеет
            left = albedo + np.maximum(np.nan_to_num(get('SubsurfaceColor', 3)), 0.0) if self.lib.recipe > 2 else albedo
            less = np.clip(1.0 - left.max(1) / np.maximum(was, 1e-3), 0.0, 1.0) * (was > 1e-3) * on
            glow = glow * np.float32(self.lib.bright.get(self.path, 1.0))
            return {'pix': P, 'z': z.astype(np.float32), 'rgb': np.zeros_like(albedo), 'glow': np.minimum(glow, HOT) * on[:, None], 'a': less.astype(np.float32), 'cover': alpha}
        if self.smears:                                        # цвет точки готов, а что ярче белого — отдельно
            done = np.clip(np.nan_to_num(get('PixelColor', 4)), 0.0, 1.0)
            return {'pix': P, 'z': z.astype(np.float32), 'rgb': done[:, :3], 'glow': np.zeros_like(albedo), 'a': done[:, 3], 'extra': np.minimum(env.spare, HOT)}
        lie, own = self._lies(world, nrm), 'PixelColor' in st or not self.lit
        if 'PixelColor' in st:
            done = np.nan_to_num(get('PixelColor', 4))
            rgb, alpha, glow = np.clip(done[:, :3], 0.0, HOT), np.clip(done[:, 3], 0.0, 1.0), np.zeros_like(albedo)
        elif self.turf:
            rgb = self._raised(get, camera, P, side)
        elif self.lit:
            if env.soil is not None:
                own = self._burnt(albedo, env.soil)
                st['WorldNormal'] = V(PIX, G.unit(get('WorldNormal', 3) * own + np.array([[0.0, 0.0, -1.0]], np.float32) * (1.0 - own)).astype(np.float32))
                st['SpecularColor'] = V(PIX, get('SpecularColor', 3) * own)
            cloud = CLOUD if self.lib.recipe > 1 and env.soil is None and not self.mode.startswith(('Opaque', 'AlphaTest')) else 0.0
            rgb = self._light(get, st, albedo, look, camera, env.lit, env.near, (1.0 if self.solid() else 0.5) * self.lib.matt.get(self.path, 1.0), cloud)
        else:                                                  # цвет слоя без освещения — тоже его свет: доля из правила действует и на него
            rgb = albedo * np.float32(self.gain) if self.lib.recipe > 2 else albedo
        glow = glow * np.float32(self.gain)
        if self.path in self.lib.bright:                       # правило связки: на записи боя слой во столько раз ярче
            rgb, glow = (np.minimum(c * np.float32(self.lib.bright[self.path]), HOT) for c in (rgb, glow))
        if self.path in self.lib.veil:                         # правило связки: чёрное по файлам в бою затянуто светом вокруг
            rgb = rgb + np.float32(self.lib.veil[self.path])
        if lie is not None:
            more = OVER if self.lib.over is None else np.full(3, self.lib.over, np.float32)
            over = lambda c: c * (1.0 + (c @ more[:, None] / np.maximum(c.sum(1, keepdims=True), 1e-6) - 1.0) * lie) if self.flat else c
            if own:
                rgb = over(rgb)
            elif self.lib.over is not None:                    # связка с effects.floor: света на лежащем столько же, сколько на земле вокруг
                rgb = rgb + lie * (self._as_floor(get, st, albedo, look, camera, P, side, env) - rgb)
            else:                                              # темнее самого пола от этого не станет, а света на лежащем столько же, сколько на земле под ним
                dim, ground = 1.0 - (1.0 - LYING) * lie, self._under(camera, P, side)
                floor = ground.max(1, keepdims=True)
                rgb = rgb * (dim + (1.0 - dim) * np.minimum(floor / np.maximum(rgb.max(1, keepdims=True), 1e-6), 1.0))
                back = albedo + np.maximum(np.nan_to_num(get('SpecularColor', 3)), 0.0) + np.maximum(np.nan_to_num(get('SubsurfaceColor', 3)), 0.0)
                back = back / np.float32(G.SOIL)               # во сколько раз она отражает больше голой земли; светлее пола не делаем, оттенок её
                rgb = np.maximum(rgb, lie * ground * back / np.maximum(back.max(1, keepdims=True), 1.0))
            glow = over(glow)
        if gone is not None and gone.any():
            stay = (~gone).astype(np.float32)
            rgb, glow, alpha = rgb * stay[:, None], glow * stay[:, None], alpha * stay
        seen = alpha * (rgb + glow).max(1) if self.mode == 'Additive' else alpha
        self.rough[0] += float(np.abs(seen[right] - seen[right + 1]).sum())
        self.rough[1] += float(seen.sum())
        return {'pix': P, 'z': z.astype(np.float32), 'rgb': rgb, 'glow': glow, 'a': alpha}

    def _varyings(self, state):
        pass

    @staticmethod
    def _slope(scr, uv, tri, T):
        """На сколько u и v меняются за точку кадра вправо и вниз — по треугольникам: n × 2 × 2."""
        a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
        e1, e2, d1, d2 = scr[b, :2] - scr[a, :2], scr[c, :2] - scr[a, :2], uv[b] - uv[a], uv[c] - uv[a]
        det = e1[:, 0] * e2[:, 1] - e2[:, 0] * e1[:, 1]
        det = np.where(np.abs(det) < 1e-6, 1e-6, det)[:, None]
        return np.stack([(d1 * e2[:, 1:] - d2 * e1[:, 1:]) / det, (d2 * e1[:, :1] - d1 * e2[:, :1]) / det], 1)[T].astype(np.float32)

    def _lies(self, world, nrm):
        """Насколько точка — часть того, что лежит на полу: лужи, капли, трещины (0…1). У пыли и у кусков самой земли — None."""
        if 'AlphaBlend' not in self.mode or self.mode.startswith('DownScaled') or self.earth:
            return None
        return (np.clip(1.0 + (world[:, 2] + self.lift + self.lib.above) / LOW, 0.0, 1.0) * np.clip((np.abs(nrm[:, 2]) - 0.7) / 0.25, 0.0, 1.0)).astype(np.float32)[:, None]

    def _raised(self, get, camera, P, side):
        """Сам пол, который вздыбила борозда: цвет остаётся его собственным, меняется только свет на склонах."""
        sun, sky = np.asarray(camera.sun, np.float32), SKY.astype(np.float32)
        lit = lambda n: np.maximum(n @ sun, 0.0)[:, None] * np.float32(SUN) + sky
        return self._under(camera, P, side) * (lit(G.unit(get('WorldNormal', 3))) / lit(np.array([[0.0, 0.0, -1.0]], np.float32)))

    def _soil(self, camera, P, side, look, light):
        """Пол под точками без света съёмки: слой осветит его снова, и там, где у слоя нет рельефа, выйдет тот же самый пол."""
        up = np.array([[0.0, 0.0, -1.0]], np.float32)
        lit = (np.maximum(up @ np.asarray(camera.sun, np.float32), 0.0)[:, None] * np.float32(SUN) + SKY.astype(np.float32)) * light
        if camera.lamps:
            lit = lit + L.shine(camera.lamps, np.asarray(camera.pos, np.float32) - look, np.tile(up, (len(P), 1)))
        return self._under(camera, P, side) / np.maximum(lit, 1e-4)

    def _as_floor(self, get, state, albedo, look, camera, P, side, env):
        """Слой под тем же светом, что пол под ним: одного цвета с землёй (SOIL) он сольётся с полом, вдвое темнее её — будет вдвое темнее
        пола. Свет съёмки на телах впятеро сильнее, чем на полу, и чёрный песок в нём выходил бы серым."""
        k = self._soil(camera, P, side, look, env.lit) / np.float32(G.SOIL)
        share = {'SpecularColor': k * env.lit, 'SubsurfaceColor': k}       # у блика своего множителя света нет (_light)
        same = lambda name, n: get(name, n) * share[name] if name in share else get(name, n)
        return self._light(same, state, albedo * k, look, camera, env.lit, env.near, 1.0 if self.solid() else 0.5)

    @staticmethod
    def _burnt(albedo, soil):
        """Насколько след зачернил землю, у которой берёт цвет (0…1): настолько видны его рельеф и блик. У земли арены они свои, не слабее, и
        на записи боя за краем ожога она прежняя; а пол съёмки гладкий, и камни следа лежали бы на нём кругом во весь его размер."""
        return np.clip(1.0 - albedo.max(1) / np.maximum(soil.max(1), 1e-6), 0.0, 1.0)[:, None].astype(np.float32)

    @staticmethod
    def _under(camera, P, side):
        """Цвет того, что уже нарисовано под точками."""
        if camera.picture is None:
            return np.zeros((len(P), 3), np.float32)
        have = int(round(math.sqrt(len(camera.picture))))
        if have < side:                                        # точки взяты чаще, чем есть в кадре
            k = side // have
            return camera.picture[P // side // k * have + P % side // k].astype(np.float32)
        k = have // side
        return camera.picture[(P // side * side * k + P % side) * k].astype(np.float32)

    @staticmethod
    def _ways(pos, uv, tri):
        """Куда и на сколько мировых единиц идут u и v — по треугольникам."""
        a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
        e1, e2, d1, d2 = pos[b] - pos[a], pos[c] - pos[a], uv[b] - uv[a], uv[c] - uv[a]
        det = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
        det = np.where(np.abs(det) < 1e-12, 1e-12, det)[:, None]
        return (e1 * d2[:, 1:] - e2 * d1[:, 1:]) / det, (e2 * d1[:, :1] - e1 * d2[:, :1]) / det

    @classmethod
    def _stretch(cls, pos, uv, tri, T):
        """Мировых единиц в единице u и v — по точкам кадра."""
        return tuple(np.linalg.norm(v, axis=1)[T][:, None].astype(np.float32) for v in cls._ways(pos, uv, tri))

    @staticmethod
    def _light(get, state, albedo, look, camera, light, near=(), gloss=1.0, back=0.0):
        """Свет съёмки: солнце и ровный фон. Просвечивание огибает форму тем дальше, чем больше SubsurfaceTranslucency. Блик — по
        гладкости и без прибавки света, которую съёмка даёт телу: иначе мокрое выглядит железным. back — см. effect_light.shine."""
        n = G.unit(get('WorldNormal', 3))
        sun = np.asarray(camera.sun, np.float32)
        nl = n @ sun
        sky = SKY.astype(np.float32)
        rgb = albedo * (np.maximum(nl, 0.0)[:, None] * np.float32(SUN) + sky)
        thin = np.maximum(np.nan_to_num(get('SubsurfaceColor', 3)), 0.0)
        if thin.any():
            through, front = (get(k, 1)[:, 0] if k in state else np.float32(1.0) for k in ('SubsurfaceTranslucency', 'SubsurfaceFrontScattering'))
            wrap = np.clip((nl + through) / (1.0 + through), 0.0, 1.0) * (np.clip(1.0 - nl, 0.0, 1.0) * (1.0 - front) + front)
            rgb = rgb + thin * (wrap[:, None] * np.float32(SUN) + sky)
        rgb = rgb * np.float32(light)
        if camera.lamps:
            at = (np.asarray(camera.pos) - look).astype(np.float32)
            rgb = rgb + albedo * L.shine(camera.lamps, at, n, back)
            if thin.any():
                rgb = rgb + thin * L.shine(camera.lamps, at, n, 1.0)
        spec = np.maximum(np.nan_to_num(get('SpecularColor', 3)), 0.0)
        if spec.any():
            eye = G.unit(look)
            half = G.unit(eye + sun)
            rough = np.clip(1.0 - get('Glossiness', 1)[:, 0], 0.12, 1.0) ** 2
            bumps = np.zeros(len(n), np.float32)                 # рельеф мельче точки блестит размыто, а не искрами
            for a, b in near:
                d = ((n[a] - n[b]) ** 2).sum(1)
                bumps[a] = np.maximum(bumps[a], d)
                bumps[b] = np.maximum(bumps[b], d)
            rough = np.sqrt(np.minimum(rough * rough + np.minimum(bumps, 0.4), 1.0))
            power = 2.0 / (rough * rough) - 2.0 + 1e-3
            shine = (power + 2) / 8 * np.power(np.clip((n * half).sum(1), 1e-4, 1.0), power) * np.maximum(nl, 0.0) * np.float32(SUN)
            rgb = rgb + spec * (np.minimum(shine, 12.0)[:, None] + sky) * np.float32(gloss)
        return rgb


# ---------- следы снарядов

UV_WHOLE, UV_WAY, UV_TIME = '0', '1', '2'        # uv_mode ленты: рисунок на всю длину, по пройденному пути, по времени; '3' — берёт материал
KNOT, KNOTS = 12.0, 90                           # узел следа с длиной — через столько единиц пути, но не больше стольких
TRAIL_FACES = {'VertexTrailPhase': 'TrailPhase', 'VertexTrailPivot': 'TrailPivot', 'VertexTrailStartTime': 'TrailStartTime', 'VertexTrailUVMovingSquare': 'TrailUVMovingSquare',
               'VertexTrailUVStandingSquare': 'TrailUVStandingSquare', 'VertexTrailUVMovingNormalized': 'TrailUVMovingNormalized',
               'VertexTrailUVStandingNormalized': 'TrailUVStandingNormalized', 'VertexTrailWidth': 'TrailWidth', 'VertexTrailScale': 'TrailScale'}


TRAIL_OLD = {'opacity': 'color_a', 'r': 'color_r', 'g': 'color_g', 'b': 'color_b', 'scale': 'scale', 'emit_scale': 'emit_scale',
             'emit_opacity': 'emit_color_a', 'emit_r': 'emit_color_r', 'emit_g': 'emit_color_g', 'emit_b': 'emit_color_b'}


CURVE_WAYS = {'Linear', 'Flat', 'Smooth', 'Custom', 'CustomSmooth'}


def trail_curve(w):
    """Кривая ленты из слов строки: «сколько [vРазброс] время значение способ …», у формата 2 — «чисел в ключе, сколько ключей, время
    значения способ …». -> [(доли жизни куска, значения)] — по кривой на число ключа; не кривая — None. Время пишут и в секундах, и в
    долях, а срок куска меняют отдельно от кривой, поэтому она всегда на всю жизнь: последний ключ — её конец."""
    for wide in (True, False):
        try:
            k, n = (int(w[0]), int(w[1])) if wide else (1, int(w[0]))
            i, keys = 2 if wide else 1 + w[1].startswith('v'), []
            for _ in range(n):
                keys.append(([float(x) for x in w[i:i + 1 + k]], w[i + 1 + k]))
                i += 2 + k
                own = [float(x) for x in w[i:i + 2]] if keys[-1][1] == 'Custom' else []
                keys[-1] += (own,)
                i += len(own)
        except (ValueError, IndexError):
            continue
        if keys and k > 0 and len(w) - i <= wide and all(way in CURVE_WAYS for _v, way, _own in keys):
            break
    else:
        return None
    end = keys[-1][0][0] or 1.0
    out = []
    for c in range(k):
        pts = [{'time': v[0], 'value': v[1 + c], 'type': way, **dict(zip(('left_dt', 'right_dt'), own))} for v, way, own in keys]
        plain = all(way == 'Linear' for _v, way, _own in keys)
        x = np.array([v[0] for v, _way, _own in keys]) if plain else np.linspace(keys[0][0][0], end, 97)
        out.append((x / end, np.array([v[1 + c] for v, _way, _own in keys]) if plain else G.Curve({'points': pts}).at(x)))
    return out


def trail_layers(text):
    """Ленты файла .trl: [{имя: число, строка или кривая (время, значение)}]. У прежнего формата кривая — семь чисел подряд (восьмое —
    разброс) под своим именем."""
    out = []
    for block in re.findall(r'^\{\s*$(.*?)^\}', text, re.S | re.M):
        lay_ = {}
        for line in block.splitlines():
            w = line.split()
            if len(w) < 2 or w[0].startswith('"'):
                continue
            curve = trail_curve([x.strip('"') for x in w[1:]])
            if curve and len(curve) == 4:
                lay_.update({w[0] + '_' + c: row for c, row in zip('rgba', curve)})
            elif curve:
                lay_[w[0]] = curve[0]
            elif w[0] in TRAIL_OLD and len(w) in (8, 9):
                lay_[TRAIL_OLD[w[0]]] = (np.linspace(0.0, 1.0, 7), np.array([float(x) for x in w[1:8]]))
            else:
                lay_[w[0]] = line.split(None, 1)[1].strip().strip('"')
        if lay_.get('material'):
            out.append(lay_)
    return out


class Trail(Pass):
    """Лента следа за одной точкой: лежит по пройденному пути, повёрнута к камере и расходится на свой размер в обе стороны
    от него — полная ширина вдвое больше размера."""

    instant = False                                            # её смаз тянется за взмахом, а не вспыхивает в миг удара

    def __init__(self, lib, layer, seed):
        self.mesh, self.path, self.layer = QUAD, layer['material'], layer
        self.insts, self.lib, self.group, self.parts = lib.material(self.path), lib, 1, False
        self.gain = lib.gain.get((self.path, ''), 1.0)
        rnd = np.random.default_rng(seed)
        self.seed, self.synced = float(rnd.random()), tuple(float(x) for x in rnd.random(2))
        self.lasts = float(layer.get('segment_duration') or 0.3) * (1 + (rnd.random() * 2 - 1) * float(layer.get('segment_duration_variance') or 0))
        self.far = max(float(layer.get('trail_length') or 0) + (rnd.random() * 2 - 1) * float(layer.get('trail_length_variance') or 0), 0.0) if lib.recipe > 2 else 0.0
        self.far_part = min(max(float(layer.get('duration_length_ratio') or 0), 0.0), 1.0) if self.far else 0.0
        self.stretch, self.uv = float(layer.get('texture_stretch') or 1), str(layer.get('uv_mode') or UV_WHOLE)
        self._modes()

    def curve(self, name, x, default=1.0):
        c = self.layer.get(name)
        return np.interp(x, *c) if isinstance(c, tuple) else np.full_like(x, default)

    def knots(self, path, a, b):
        """Мгновения от нынешнего b к старому a, по которым строится след, и какую долю своей длины он к каждому прошёл. След с
        trail_length кончается не только через свой срок, но и дальше этого пути от лезвия (duration_length_ratio — насколько путь
        считается): быстрый взмах тащит за собой короткую дугу, а не весь свой путь."""
        n = max(int((b - a) * 120), 3) + 1
        if not self.far_part:
            return np.linspace(b, a, n), None
        when = np.linspace(b, a, 2 * n)
        far = np.array([path(x) for x in when])
        far = far if far.ndim == 2 else far.mean(1)
        far = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(far, axis=0), axis=1))]) * (self.far_part / self.far)
        if far[-1] > 1.0:
            a = float(np.interp(1.0, far, when))
        fine = np.linspace(b, a, max(n, min(int(min(far[-1], 1.0) * self.far / KNOT), KNOTS)) + 1)
        return fine, np.interp(-fine, -when, far)

    def drift(self, phase):
        """Куда уехали куски ленты с тех пор, как их оставили: у пламени и песка своя скорость (velocity_world — по осям места)."""
        x, out = np.linspace(0.0, 1.0, 97), np.zeros((len(phase), 3))
        for k, axis in enumerate('xyz'):
            v = self.curve('velocity_world_' + axis, x, 0.0)
            if v.any():
                out[:, k] = self.lasts * np.interp(phase, x, np.concatenate([[0.0], np.cumsum((v[1:] + v[:-1]) / 2) / 96]))
        return out

    def shade(self, em, snap, camera, side, scene, light, textures, room=ROOM):
        """snap: path(t) — место точки, t — сейчас, t0…t1 — когда она оставляет след."""
        t, t0, t1 = snap['t'], snap['t0'], snap['t1']
        a, b = max(t0, t - self.lasts), min(t, t1)
        if b - a < 1e-3:
            return None
        when, gone = self.knots(snap['path'], a, b)
        n, phase = len(when), np.clip((t - when) / self.lasts, 0, 1)
        p = np.array([snap['path'](x) for x in when]) + self.drift(phase)
        phase = phase if gone is None else np.clip(np.maximum(phase, gone), 0, 1)
        way = np.gradient(p, axis=0)
        eye = np.asarray(camera.pos) - p
        bi = G.unit(np.cross(way, eye))
        size = self.curve('scale', phase) * self.curve('emit_scale', np.zeros(n))
        far = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
        begun = np.array([snap['path'](x) for x in np.linspace(t0, a, max(int((a - t0) * 120), 1) + 1)])
        way_from = float(np.linalg.norm(np.diff(begun, axis=0), axis=1).sum()) + far[-1] - far      # путь от начала следа
        both = lambda v: np.repeat(v, 2, 0)
        across = np.tile([0.0, 1.0], n)[:, None]
        env = DrawEnv(textures, camera, self.lib.above)
        env.new, env.light, env.count, env.total, env.numbers, env.stored = False, light, 1, 1, np.zeros(1, np.int64), {}
        env.seed, env.synced, env.time, env.t0, env.t1 = self.seed, self.synced, t, t - t0, t - t0
        env.origin = tuple(p[0])
        env.part_of = {VERT: np.zeros(2 * n, np.int64)}
        run = G.Run(self.lib, list(self.insts), {}, env)
        run.phase = VERT
        side_v = both(bi) * (1 - 2 * across) * both(size)[:, None]
        st = run.state
        put = lambda k, v: st.__setitem__(k, V(VERT, np.asarray(v, float)))
        put('VertexPosition', np.concatenate([both(p) + side_v, np.ones((2 * n, 1))], 1))
        put('VertexNormal', both(G.unit(np.cross(bi, way))))
        put('VertexTangent', np.concatenate([both(G.unit(way)), np.ones((2 * n, 1))], 1))
        put('VertexBinormal', both(bi))
        put('VertexTrailPivot', both(p))
        put('VertexTrailPhase', both(phase)[:, None])
        put('VertexTrailStartTime', both(when - t0)[:, None])
        wide = both(size)[:, None] * across                     # «Square» — в метрах: рисунок не растягивается вместе с лентой
        put('VertexTrailWidth', wide)
        put('VertexTrailScale', both(size)[:, None])
        along = lambda x, y=across: np.concatenate([both(x * self.stretch)[:, None], y], 1)
        put('VertexTrailUVMovingSquare', along(far * 0.01, wide * 0.01))
        put('VertexTrailUVStandingSquare', along(way_from * 0.01, wide * 0.01))
        put('VertexTrailUVMovingNormalized', along(far / max(far[-1], 1e-5)))
        put('VertexTrailUVStandingNormalized', along(way_from * 0.01))
        put('VertexUV', along({UV_WHOLE: phase, UV_TIME: 10 * (when - t0)}.get(self.uv, way_from * 0.01)))
        put('VertexColor', both(np.stack([self.curve('color_' + c, phase) * self.curve('emit_color_' + c, np.zeros(n)) for c in 'rgba'], 1)))
        run.stages(G.VERTEX_STAGES)
        full = lambda name, k: G._full(G._wide(run.lift(run.read(name), VERT), k), 2 * n)
        i = np.arange(n - 1)[:, None] * 2
        tri = np.concatenate([i + [[0, 1, 3]], i + [[0, 3, 2]]])
        return self._cover(run, env, full, tri, np.zeros(2 * n, np.int64), np.zeros(2 * n, bool), camera, side, scene, light, room)

    def _varyings(self, state):
        for a, b in TRAIL_FACES.items():
            if a in state:
                state[b] = state[a]


class Ribbon(Trail):
    """Лента следа между костями группы (лезвие, пальцы): поперёк неё — кости, какими они были в миг, когда оставили этот кусок."""

    ACROSS = 6                                                 # на столько полос она поделена поперёк
    cloud = False
    fines = False                                              # её саму считают чаще (shade)

    def row(self, snap, t):
        """Кости группы в миг t в том порядке, в каком рисунок лежит поперёк ленты: reverse_bone_group — от последней к первой."""
        bones = np.asarray(snap['path'](t), float)
        return bones[::-1] if self.layer.get('reverse_bone_group') == '1' else bones

    def shade(self, em, snap, camera, side, scene, light, textures, room=ROOM):
        """Светлая кромка следа тоньше точки кадра: лента считается в FINE раз чаще и сводится — иначе край шёл бы ступеньками."""
        if self.earth or self.solid():
            return self._band(em, snap, camera, side, scene, light, textures, room)
        finer = lambda a: np.repeat(np.repeat(a.reshape(side, side, -1), FINE, 0), FINE, 1)
        near = copy.copy(camera)
        near.picture = None if camera.picture is None else finer(camera.picture).reshape(-1, 3)
        f, wide = self._band(em, snap, near, side * FINE, finer(scene).ravel(), light, textures, room * FINE ** 2), side * FINE
        if f is None or self.bends:
            return f                                           # искажённое место картинки берётся в FINE раз чаще — сводится уже цвет
        pix, at = np.unique(f['pix'] // wide // FINE * side + f['pix'] % wide // FINE, return_inverse=True)
        whole = lambda v: np.bincount(at, v, len(pix)).astype(np.float32)
        a, own = whole(f['a']), self.mode in OWN
        part = np.ones_like(f['a']) if own else f['a']         # цвет, ещё не умноженный на непрозрачность, — средний по ней
        by = np.float32(FINE ** 2) if own else np.maximum(a, 1e-6)
        mean = lambda c: np.stack([whole(c[:, k] * part) / by for k in range(3)], 1)
        if self.lib.recipe > 1 and not own:                    # на повороте лента ложится сама на себя: куски закрывают, а не складываются
            spot, to = np.unique(f['pix'], return_inverse=True)
            shut = 1.0 - np.exp(np.bincount(to, np.log(np.maximum(1.0 - f['a'], 1e-6))))
            a = np.bincount(np.searchsorted(pix, spot // wide // FINE * side + spot % wide // FINE), shut, len(pix)).astype(np.float32)
        return {'pix': pix, **{k: whole(f[k]) / whole(np.ones_like(f['z'])) for k in ('z', 'front')}, 'rgb': mean(f['rgb']), 'glow': mean(f['glow']), 'a': a / np.float32(FINE ** 2)}

    def _band(self, em, snap, camera, side, scene, light, textures, room):
        """snap: path(t) — места костей (k×3), t — сейчас, t0…t1 — когда они оставляют след."""
        t, t0, t1 = snap['t'], snap['t0'], snap['t1']
        a, b = max(t0, t - self.lasts), min(t, t1)
        if b - a < 1e-3:
            return None
        when, gone = self.knots(snap['path'], a, b)
        n, m = len(when), self.ACROSS + 1
        aged, born = np.clip((t - when) / self.lasts, 0, 1), np.clip((when - t0) / max(t1 - t0, 1e-6), 0, 1)
        phase = aged if gone is None else np.clip(np.maximum(aged, gone), 0, 1)
        size = self.curve('scale', phase) * self.curve('emit_scale', born)
        lines = [across(self.row(snap, x), m) for x in when]     # (точки поперёк, ширина) в каждый миг
        p, wide = np.array([l[0] for l in lines]) + self.drift(aged)[:, None], np.array([l[1] for l in lines]) * size
        mid = p.mean(1)
        self.turf = self.earth and bool((p[..., 2] > -LOW).all())      # идёт по земле и красится под неё: это борозда
        p = mid[:, None] + (p - mid[:, None]) * size[:, None, None]
        step = lambda c: np.linalg.norm(np.diff(c, axis=0), axis=1)
        far = np.concatenate([[0.0], np.cumsum(step(mid))])
        begun = np.array([across(snap['path'](x), m)[0].mean(0) for x in np.linspace(t0, a, max(int((a - t0) * 60), 1) + 1)])
        way_from = float(step(begun).sum()) + far[-1] - far    # путь от начала следа
        both = lambda v: np.repeat(np.asarray(v, float), m, 0)
        v = np.tile(np.linspace(0.0, 1.0, m), n)
        env = DrawEnv(textures, camera, self.lib.above)
        env.new, env.light, env.count, env.total, env.numbers, env.stored = False, light, 1, 1, np.zeros(1, np.int64), {}
        env.seed, env.synced, env.time, env.t0, env.t1 = self.seed, self.synced, t, t - t0, t - t0
        env.origin = tuple(mid[0])
        env.part_of = {VERT: np.zeros(n * m, np.int64)}
        run = G.Run(self.lib, list(self.insts), {}, env)
        run.phase = VERT
        st = run.state
        put = lambda k, x: st.__setitem__(k, V(VERT, np.asarray(x, float)))
        flat = p.reshape(-1, 3)
        way, side_v = np.gradient(p, axis=0).reshape(-1, 3), np.gradient(p, axis=1).reshape(-1, 3)
        way = np.where(np.linalg.norm(way, axis=1, keepdims=True) < 1e-6, mid[0] - mid[-1], way)      # рукоять бывает на месте
        nrm = G.unit(np.cross(way, side_v))
        nrm = np.where((nrm * (np.asarray(camera.pos) - flat)).sum(1, keepdims=True) < 0, -nrm, nrm)
        put('VertexPosition', np.concatenate([flat, np.ones((n * m, 1))], 1))
        put('VertexNormal', nrm)
        put('VertexTangent', np.concatenate([G.unit(way), np.ones((n * m, 1))], 1))
        put('VertexBinormal', G.unit(side_v))
        put('VertexTrailPivot', both(mid))
        put('VertexTrailPhase', both(phase)[:, None])
        put('VertexTrailStartTime', both(when - t0)[:, None])
        w = (both(wide) * (v - 0.5))[:, None]
        put('VertexTrailWidth', w)
        put('VertexTrailScale', both(size)[:, None])
        along = lambda x, y=v[:, None]: np.concatenate([both(x)[:, None] * self.stretch, y], 1)
        put('VertexTrailUVMovingSquare', along(far * 0.01, w * 0.01))
        put('VertexTrailUVStandingSquare', along(way_from * 0.01, w * 0.01))
        put('VertexTrailUVMovingNormalized', along(far / max(far[-1], 1e-5)))
        put('VertexTrailUVStandingNormalized', along(way_from * 0.01))
        put('VertexUV', along({UV_WHOLE: phase, UV_TIME: 10 * (when - t0)}.get(self.uv, way_from * 0.01)))
        put('VertexColor', both(np.stack([self.curve('color_' + c, phase) * self.curve('emit_color_' + c, born) for c in 'rgba'], 1)))
        run.stages(G.VERTEX_STAGES)
        full = lambda name, k: G._full(G._wide(run.lift(run.read(name), VERT), k), n * m)
        i = (np.arange(n - 1)[:, None] * m + np.arange(m - 1)[None]).reshape(-1, 1)
        tri = np.concatenate([i + [[0, 1, m + 1]], i + [[0, m + 1, m]]])
        return self._cover(run, env, full, tri, np.zeros(n * m, np.int64), np.zeros(n * m, bool), camera, side, scene, light, room)


def across(bones, m):
    """Ряд костей (k×3) → m точек поровну вдоль него и его длина; через три кости и больше — плавной кривой."""
    p = np.asarray(bones, float)
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
    if s[-1] < 1e-6:
        return np.repeat(p[:1], m, 0), 0.0
    keep = np.concatenate([[True], np.diff(s) > 1e-9])
    p, s = p[keep], s[keep]
    x = np.linspace(0.0, s[-1], m)
    if len(p) == 2:
        return p[0] + (p[1] - p[0]) * (x / s[-1])[:, None], float(s[-1])
    slope = np.gradient(p, s, axis=0)
    i = np.clip(np.searchsorted(s, x, side='right') - 1, 0, len(p) - 2)
    h = (s[i + 1] - s[i])[:, None]
    u = (x - s[i])[:, None] / h
    return ((2 * u ** 3 - 3 * u ** 2 + 1) * p[i] + (u ** 3 - 2 * u ** 2 + u) * h * slope[i]
            + (3 * u ** 2 - 2 * u ** 3) * p[i + 1] + (u ** 3 - u ** 2) * h * slope[i + 1]), float(s[-1])


# ---------- сетки без частиц

OWN_STAGES, WORLD_STAGES = G.stages(G.VERTEX_BASES[:3]), G.stages(G.VERTEX_BASES[3:])      # до места вершины в мире и после


class Skin(Pass):
    """Часть сетки со своим материалом: лужа на полу, частица прежнего формата."""

    under = None                                               # картинки материала под проходом, который его наследует (Glow)
    still = None                                               # нормали и касательные тела в позе сборки: не меняются, считаются раз

    def __init__(self, lib, mesh, base, seed=0, mode=None, cull=False):
        self.mesh, self.path, self.lib, self.group, self.parts, self.cull = mesh, base, lib, 1, False, cull
        self.gain = lib.gain.get((base, ''), 1.0)
        self.insts = lib.material(base)
        rnd = np.random.default_rng(seed)
        self.seed, self.synced = float(rnd.random()), tuple(float(x) for x in rnd.random(2))
        self._modes()
        self.mode = mode or self.mode                          # у частиц прежнего формата способ смешивания свой, не из материала

    def shade(self, em, snap, camera, side, scene, light, textures, room=ROOM):
        """snap: local — вершины в осях модели, origin и scale — её место и размер, grow — во сколько раз луч растянут по своим
        осям (в local уже учтено), t и start — часы петли и начало, lines — величины анимации по времени, uv и colour — развёртка и
        цвет точек, если их меняют кости (boss_fx.Thing.tint)."""
        m, local, scale = self.mesh, np.asarray(snap['local'], float), float(snap.get('scale') or 1.0)
        n = len(local)
        env = DrawEnv(textures, camera, self.lib.above)
        env.new, env.light, env.count, env.total, env.numbers, env.stored = False, light, 1, 1, np.zeros(1, np.int64), {}
        env.seed, env.synced, env.time, env.t0, env.t1 = self.seed, self.synced, snap['t'], snap['t'] - snap['start'], snap['t'] - snap['start']
        env.origin, env.scale, env.lines, env.duration, env.own = tuple(snap['origin']), scale, snap.get('lines') or {}, 1.0, self.under
        raw = local if m.get('raw') is None else m['raw']      # место точки в файле сетки — до костей: вершины игра двигает позже
        env.mesh_pos, env.mesh_uv = np.concatenate([raw, np.ones((n, 1))], 1), snap.get('uv', m['uv'])
        env.mesh_nrm, env.mesh_tan = snap.get('nrm', m.get('nrm')), snap.get('tan', m.get('tan'))
        env.part_of = {VERT: np.zeros(n, np.int64)}
        run = G.Run(self.lib, list(self.insts), {}, env)
        run.phase = VERT
        st = run.state
        put = lambda k, v: st.__setitem__(k, V(VERT, np.asarray(v, float)))
        full = lambda name, k: G._full(G._wide(run.lift(run.read(name), VERT), k), n)
        put('VertexUV', snap.get('uv', m['uv']))
        put('VertexColor', np.array(np.broadcast_to(np.asarray(snap.get('colour', (1.0, 1.0, 1.0, 1.0)), float), (n, 4))))      # один на всех или у каждой точки свой
        rows, at, grow = snap.get('rows'), np.asarray(snap['origin'], float), np.asarray(snap.get('grow') or (1.0, 1.0, 1.0), float)
        env.rows, env.grow = rows, grow
        if rows is None:
            moved, rest = 0.0, G.VERTEX_STAGES
            if self.body and self.lib.recipe > 2:              # до костей графы видят тело в позе сборки, в осях и размере файла сетки
                if self.still is None:
                    self.still = axes_of(raw, m['uv'], m['tri'], self.place)
                self._own(run, put, full, [raw, self.still[0], self.still[1][:, :3]], self.still[1][:, 3:], G.stages(G.VERTEX_BASES[:1]))
                moved, rest = (full('VertexPosition', 3) - raw) * float(m.get('size') or 1.0), G.stages(G.VERTEX_BASES[1:])
            put('VertexPosition', np.concatenate([local * scale + at + moved, np.ones((n, 1))], 1))
            put('VertexNormal', env.mesh_nrm)
            put('VertexTangent', env.mesh_tan)
            run.stages(rest)
        else:                                                  # объект на часах игры: до места в мире графы видят его сетку в её осях
            own = (lambda a: a[:, :3] @ rows.T), (lambda a: a[:, :3] @ rows)
            self._own(run, put, full, [raw, own[0](env.mesh_nrm), own[0](env.mesh_tan)], env.mesh_tan[:, 3:], G.stages(G.VERTEX_BASES[:1]))
            moved = own[0](local) / grow + full('VertexPosition', 3) - raw      # кости: сдвиг, который дал граф, — поверх позы
            put('VertexPosition', np.concatenate([moved, np.ones((n, 1))], 1))
            run.stages(G.stages(G.VERTEX_BASES[1:3]))
            put('VertexPosition', np.concatenate([own[1](full('VertexPosition', 3) * grow) * scale + at, np.ones((n, 1))], 1))      # луч растягивает само место в мире
            put('VertexNormal', own[1](full('VertexNormal', 3)))
            put('VertexTangent', np.concatenate([own[1](full('VertexTangent', 3)), env.mesh_tan[:, 3:]], 1))
            run.stages(WORLD_STAGES)
        return self._cover(run, env, full, m['tri'], np.zeros(n, np.int64), np.zeros(n, bool), camera, side, scene, light, room)

    @staticmethod
    def _own(run, put, full, pnt, hand, names):
        """Этапы names по вершинам в осях самой сетки: pnt — место, нормаль и касательная."""
        ones = np.ones((len(pnt[0]), 1))
        put('VertexPosition', np.concatenate([pnt[0], ones], 1))
        put('VertexNormal', pnt[1])
        put('VertexTangent', np.concatenate([pnt[2], hand], 1))
        run.stages(names)


class Swarm(Skin):
    """Частицы одного испускателя прежнего формата — все разом: у каждой своё место, поворот, размер, цвет и случайное число."""

    def __init__(self, lib, mesh, base, seed=0, mode=None, cull=False):
        super().__init__(lib, mesh, base, seed, None, cull)
        if not any(i.graph.meta.get(k) for i in self.insts for k in ('overriden_blend_mode', 'overridden_blend_mode')):
            self.mode = mode or self.mode                      # свой способ у испускателя, если его не задал сам материал

    def shade(self, em, snap, camera, side, scene, light, textures, room=ROOM):
        """snap: pos — места (n×3), size — ширина и высота (n×2), angle — поворот в плоскости картинки; axes — оси частиц (n×3×3, строки) или
        None: лицом к камере, along — тогда куда смотрит её высота (или None); uv — развёртка (n×k×2), colour (n×4), chance — их
        случайные числа."""
        if 'map' in snap:
            return self._mapped(snap, camera, side, scene, light, textures, room)
        m, pos = self.mesh, np.asarray(snap['pos'], float)
        n, k = len(pos), len(m['pos'])
        axes, angle = snap.get('axes'), np.asarray(snap['angle'], float)
        self.facing = axes is None
        if axes is None:                                       # x — вправо, y — вниз по картинке, z — от камеры
            z = G.unit(pos - np.asarray(camera.pos, float))
            x = G.unit(np.cross(-np.asarray(camera.up, float)[None], z))
            y = np.cross(z, x)
            if snap.get('along') is not None:
                angle = angle + np.arctan2(-(snap['along'] * x).sum(1), (snap['along'] * y).sum(1))
            axes = np.stack([x, y, z], 1)
        c, s = np.cos(angle)[:, None], np.sin(angle)[:, None]
        x, y, z = axes[:, 0] * c + axes[:, 1] * s, axes[:, 1] * c - axes[:, 0] * s, axes[:, 2]
        size = np.asarray(snap['size'], float)
        size = (size if size.shape[1] == 3 else size[:, [0, 1, 0]])[:, :, None]      # n × 3 × 1
        axes = np.stack([x, y, z], 1)
        local = np.asarray(m['pos'], float) + [*snap.get('shift', (0.0, 0.0)), 0.0][:3]
        each = lambda a: np.tile(np.asarray(a, float), (n, 1))
        turn = lambda a, scale: np.einsum('kc,ncx->nkx', np.asarray(a, float)[:, :3], axes * scale).reshape(-1, 3)
        env = self._world(snap, pos, camera, light, textures)
        uv = np.asarray(snap['uv'], float).reshape(-1, 2) if snap.get('uv') is not None else each(m['uv'])
        env.mesh_pos, env.mesh_uv = np.concatenate([each(m['pos']), np.ones((n * k, 1))], 1), uv
        env.mesh_nrm, env.mesh_tan = G.unit(turn(m['nrm'], 1.0 / np.maximum(size, 1e-6))), np.concatenate([G.unit(turn(m['tan'], size)), each(m['tan'][:, 3:])], 1)
        owner = np.repeat(np.arange(n), k)
        env.part_of = {VERT: owner}
        run = G.Run(self.lib, list(self.insts), {}, env)
        run.phase = VERT
        put = lambda name, a: run.state.__setitem__(name, V(VERT, np.asarray(a, float)))
        full = lambda name, j: G._full(G._wide(run.lift(run.read(name), VERT), j), n * k)
        put('VertexUV', uv)
        put('VertexColor', np.asarray(snap['colour'], float)[owner])
        put('VertexPosition', np.concatenate([turn(local, size) + pos[owner], np.ones((n * k, 1))], 1))
        put('VertexNormal', env.mesh_nrm)
        put('VertexTangent', env.mesh_tan)
        run.stages(G.VERTEX_STAGES)
        tri = (m['tri'][None] + (np.arange(n) * k)[:, None, None]).reshape(-1, 3)
        return self._cover(run, env, full, tri, owner, np.zeros(n * k, bool), camera, side, scene, light, room)

    def _world(self, snap, pos, camera, light, textures):
        """Часы, случайные числа и середина частиц — то, что о них знают графы материала."""
        env, n = DrawEnv(textures, camera, self.lib.above), len(pos)
        env.new, env.light, env.count, env.total, env.numbers, env.stored = False, light, n, n, np.arange(n), {}
        env.seed, env.synced, env.time, env.t0, env.t1 = self.seed, self.synced, snap['t'], snap['t'] - snap['start'], snap['t'] - snap['start']
        env.origin, env.scale, env.lines, env.duration, env.variance = tuple(pos.mean(0)), 1.0, {}, 1.0, np.asarray(snap['chance'], float)
        return env

    def _mapped(self, snap, camera, side, scene, light, textures, room):
        """Частицы версий 2–4 (effect_old): map(камера) — матрицы частиц n×3×3 (размер, поворот и оси разом), shift — сдвиг в осях самой
        сетки. До места в мире графы видят частицу в её собственных осях. Нормали сеток, повёрнутых по движению (swept), игра ведёт той
        же матрицей, остальные — обратной. Плоскость пола (XYLock) ставит сетку зеркально; на записи боя видна и тогда сторона, чья
        нормаль смотрит на камеру (бирюзовый шар Повелителя Ямы, вихрь в кольце его бури), — по одному обходу граней была бы изнанка."""
        m, pos, maps = self.mesh, np.asarray(snap['pos'], float), snap['map'](camera)
        n, k, self.facing = len(pos), len(m['pos']), snap['facing']
        nrm, tan = (m['nrm'], m['tan']) if snap['solid'] else (np.tile([0.0, 0.0, 1.0], (k, 1)), np.tile([1.0, 0.0, 0.0, -1.0], (k, 1)))
        each = lambda a: np.tile(np.asarray(a, float), (n, 1))
        env = self._world(snap, pos, camera, light, textures)
        uv = np.asarray(snap['uv'], float).reshape(-1, 2) if snap.get('uv') is not None else each(m['uv'])
        env.mesh_pos, env.mesh_uv, env.mesh_nrm, env.mesh_tan = np.concatenate([each(m['pos']), np.ones((n * k, 1))], 1), uv, each(nrm), each(tan)
        owner = np.repeat(np.arange(n), k)
        env.part_of = {VERT: owner}
        run = G.Run(self.lib, list(self.insts), {}, env)
        run.phase = VERT
        put = lambda name, a: run.state.__setitem__(name, V(VERT, np.asarray(a, float)))
        full = lambda name, j: G._full(G._wide(run.lift(run.read(name), VERT), j), n * k)
        put('VertexUV', uv)
        put('VertexColor', np.asarray(snap['colour'], float)[owner])
        self._own(run, put, full, [each(m['pos']), env.mesh_nrm, env.mesh_tan[:, :3]], env.mesh_tan[:, 3:], OWN_STAGES)
        a, b, c = maps[:, 0], maps[:, 1], maps[:, 2]
        back = np.stack([np.cross(b, c), np.cross(c, a), np.cross(a, b)], 1) * np.sign((np.cross(a, b) * c).sum(1))[:, None, None]
        through = lambda name, by, shift=0.0: np.einsum('nkc,ncx->nkx', full(name, 3).reshape(n, k, 3) + shift, by).reshape(-1, 3)
        put('VertexPosition', np.concatenate([through('VertexPosition', maps, np.asarray(snap['shift'], float)) + pos[owner], np.ones((n * k, 1))], 1))
        put('VertexNormal', G.unit(through('VertexNormal', maps if snap.get('swept') else back)))
        put('VertexTangent', np.concatenate([G.unit(through('VertexTangent', maps)), env.mesh_tan[:, 3:]], 1))
        run.stages(WORLD_STAGES)
        turned = np.linalg.det(maps)[:, None, None] < 0
        tri = (np.where(turned, m['tri'][None, :, ::-1], m['tri'][None]) + (np.arange(n) * k)[:, None, None]).reshape(-1, 3)
        return self._cover(run, env, full, tri, owner, np.zeros(n * k, bool), camera, side, scene, light, room)


ALONE = 'сам по себе'                            # проход поверх тела одним своим материалом («StandAlone» эффект-пака)


class Glow(Skin):
    """Чем часть самого босса светит сама: свечение её материала (глаза, наросты) и добавки к нему на их часы (EffectPack).
    Цвет тела уже на кадре, поэтому кладётся только свет — и тень там, где материал свой цвет убирает."""

    body = True
    slack = 0.02                                               # только сама видимая сторона: изнанка тонкого края светиться не должна

    def __init__(self, lib, mesh, base, packs=(), seed=0, front=False):
        """front — светят только стороны, повёрнутые к камере: у полых сеток тела изнанка — те же треугольники ещё раз (effects.front).
        packs — [(с, до, материал, отдельным ли проходом)] на часах петли. Без последнего добавка дописана к материалу самого тела;
        отдельный проход рисует тело ещё раз поверх прежнего — своим способом смешивания; ALONE — одним этим материалом, а цвет и
        рельеф тела тот берёт сам (SampleAlbedoTexture)."""
        super().__init__(lib, mesh, base, seed, cull=front)
        self.holes = (self.cut or TEST) / 255.0 if self.mode.startswith('AlphaTest') else 0.0
        self.own, self.packs = self.insts, [(t0, t1, lib.material(more, 200 + 100 * k), over[0] if over else False) for k, (t0, t1, more, *over) in enumerate(packs)]
        for insts, path in [(self.own, base)] + [(more, p[2]) for (_t0, _t1, more, _over), p in zip(self.packs, packs)]:
            for i in insts:                                    # глаза и шею светят разные графы одного материала
                i.gain = lib.gain.get((path, i.graph.path.rsplit('/', 1)[-1]), 1.0)
        self.mode, self.lit, self.order, self.bends = 'PremultipliedAlphaBlend', False, -1, False      # раньше любых прозрачных слоёв
        self.place = np.unique(np.round(np.asarray(mesh['raw'], float), 3), axis=0, return_inverse=True)[1].reshape(-1)

    @staticmethod
    def shines(insts):
        return any(k[0] == 'EmissiveColor' for i in insts if not i.dead for ks in i.graph.writes.values() for k in ks)

    def ever(self):
        """Светит ли часть хоть когда-нибудь."""
        return any(self.shines(i) for i in [self.own] + [more for _t0, _t1, more, _over in self.packs]) or any(over == ALONE for *_p, over in self.packs)

    def shade(self, em, snap, camera, side, scene, light, textures, room=ROOM):
        on = [(t0, more, over) for t0, t1, more, over in self.packs if t0 - 1e-6 <= snap['t'] < t1 - 1e-6]
        inside = [(t0, more) for t0, more, over in on if not over]
        passes = [(self.own + [i for _t0, more in inside for i in more], max([t0 for t0, _more in inside] or [snap['start']]), None, self.holes)]
        passes += [(more, t0, self.way(more), 0.0) if over == ALONE else (self.own + more, t0, self.way(more), self.holes) for t0, more, over in on if over]
        if not any(self.shines(insts) for insts, *_more in passes) and not any(over == ALONE for _t0, _more, over in on):
            return None
        nrm, tan = axes_of(np.asarray(snap['local'], float), self.mesh['uv'], self.mesh['tri'], self.place)
        out, last, own = None, None, self.holes
        for insts, t0, way, holes in passes:
            self.insts, self.holes = insts, holes              # дырки вырезает рисунок тела; у прохода «сам по себе» его нет, а своя непрозрачность — это мера
            if way is None and not self.shines(insts):
                continue
            f = super().shade(em, dict(snap, nrm=nrm, tan=tan, start=t0), camera, side, scene, light, textures, room)
            last = f if f is not None else last
            out = f if way is None else self._over(out, f, way, side)
        self.holes = own
        return self._dimmed(out, last, snap, passes[-1][2] is not None)

    def _dimmed(self, out, last, snap, packed):
        """effects.dim: пока часть тела светит, свет съёмки на ней убывает — настолько, насколько ведёт названная величина; у прохода
        поверх тела — пока он плотнее половины, целиком, дальше вместе с ним."""
        part, by = self.lib.dim.get(self.path) or (1.0, None)
        if by is None or last is None or by == 'pack' and not packed:
            return out
        k = np.minimum(last['cover'] * 2.0, 1.0) if by == 'pack' else np.full(len(last['pix']), min(max(float((snap.get('lines') or {}).get(by) or 0.0), 0.0), 1.0), np.float32)
        dark = {name: v * 0 for name, v in last.items() if isinstance(v, np.ndarray)}
        dark.update(pix=last['pix'], z=last['z'], dim=np.float32(1.0 - part) * k)
        out = dict(out, dim=np.zeros(len(out['pix']), np.float32)) if out is not None else {name: v[:0] for name, v in dark.items()}
        return {name: np.concatenate([out[name], dark[name]]) for name in out if name in dark}

    @staticmethod
    def way(insts):
        """Способ смешивания отдельного прохода — последний, который задали его графы."""
        return next((m for i in reversed(insts) for m in [i.graph.meta.get('overriden_blend_mode') or i.graph.meta.get('overridden_blend_mode')] if m), 'Opaque')

    def _over(self, low, top, way, side):
        """Проход top поверх уже нарисованного low: где он плотен, прежнего под ним не видно, а его свет — в меру своей непрозрачности."""
        if top is None:
            return low
        if way not in ('Additive', 'Opaque') + BY_ALPHA + OWN:
            self.lib.skipped[(self.path, 'проход поверх тела: способ ' + way)] = 1
            return low
        share = np.ones_like(top['cover']) if way == 'Opaque' else top['cover']
        top = dict(top, glow=top['glow'] * (share[:, None] if way not in OWN else 1.0), a=top['a'] * share)
        if low is None:
            return top
        if way not in ('Additive', 'Addablend', 'DownScaledAddablend'):
            hid = np.zeros(side * side, np.float32)
            hid[top['pix']] = share
            left = 1.0 - hid[low['pix']]
            low = dict(low, glow=low['glow'] * left[:, None], a=low['a'] * left)
        return {k: np.concatenate([low[k], top[k]]) for k in low if isinstance(low[k], np.ndarray)}


def axes_of(pos, uv, tri, place):
    """Нормали и касательные сетки в позе — по треугольникам. place — номер места каждой точки: на шве развёртки точек две, а
    нормаль одна. Вторая касательная смотрит против v, как у сеток игры."""
    a, b, c = (pos[tri[:, k]] for k in range(3))
    e1, e2, d1, d2 = b - a, c - a, uv[tri[:, 1]] - uv[tri[:, 0]], uv[tri[:, 2]] - uv[tri[:, 0]]
    s = np.sign(d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1])[:, None]
    gather = lambda v, who, n: np.stack([sum(np.bincount(who[tri[:, k]], v[:, i], n) for k in range(3)) for i in range(3)], 1)
    n, own = len(pos), np.arange(len(pos))
    nrm = G.unit(gather(np.cross(e1, e2), place, int(place.max()) + 1)[place])
    tu, tv = gather((e1 * d2[:, 1:] - e2 * d1[:, 1:]) * s, own, n), gather((e2 * d1[:, :1] - e1 * d2[:, :1]) * s, own, n)
    tan = G.unit(tu - nrm * (tu * nrm).sum(1, keepdims=True))
    return nrm, np.concatenate([tan, np.where((np.cross(nrm, tan) * tv).sum(1, keepdims=True) > 0, -1.0, 1.0)], 1)


def skins_of(data, materials, path=''):
    """Сетка с костями (.smd) — по частям: [(сетка, материал)]; materials — [(материал, сколько частей подряд)] из .sm."""
    m = boss_model.smd(data, path)
    lay_, size = boss_model.layout(struct.unpack_from('<HBHI', data, data.find(b'DOLm') + 4)[3] if b'DOLm' in data else boss_model.OLD_VERTEX)
    n = len(m['pos'])
    raw = np.frombuffer(data, np.uint8, n * size, m['end'] - n * size).reshape(n, size)
    small = lambda name: raw[:, lay_[name]:lay_[name] + 4].copy().view(np.int8) / 127.0
    nrm, tan = G.unit(small('normal')[:, :3]), small('tangent')
    tan = np.concatenate([G.unit(tan[:, :3]), np.where(tan[:, 3:] < 0, -1.0, 1.0)], 1)
    own = [mat for mat, k in materials for _ in range(k)]
    out, names = [], m.get('names') or []
    for i, ((first, number), mat) in enumerate(zip(m['ranges'], own)):
        t = m['tri'][first // 3:(first + number) // 3]
        v, back = np.unique(t, return_inverse=True)
        out.append(({'pos': m['pos'][v], 'uv': m['uv'][v], 'nrm': nrm[v], 'tan': tan[v], 'tri': back.reshape(-1, 3), 'cuts': None,
                     'bones': m['bones'][v], 'weights': m['weights'][v], 'name': names[i] if i < len(names) else ''}, mat))
    return out


# ---------- наложение

def lay(colour, frags):
    """Положить прозрачные точки на кадр: по слоям, внутри слоя — от дальних к ближним. colour — side² × 3, линейный."""
    pix = np.concatenate([f['pix'] for f in frags])
    if not len(pix):
        return colour
    z = np.concatenate([f['z'] for f in frags])
    rgb = np.concatenate([f['rgb'] for f in frags])
    a = np.concatenate([f['a'] for f in frags])
    layer = np.concatenate([np.full(len(f['pix']), f['order'], np.float32) for f in frags])
    order = np.lexsort((-z, layer, pix))
    pix, rgb, a = pix[order], rgb[order], a[order]
    first = np.concatenate([[True], pix[1:] != pix[:-1]])
    start = np.maximum.accumulate(np.where(first, np.arange(len(pix)), 0))
    rank = np.arange(len(pix)) - start
    by = np.argsort(rank, kind='stable')
    ends = np.cumsum(np.bincount(rank))
    s = 0
    for e in ends:
        i = by[s:e]
        p = pix[i]
        colour[p] = colour[p] * (1 - a[i])[:, None] + rgb[i]
        s = e
    return colour


def bend(picture, move, camera, light=None, long=None, step=None):
    """Искажение готовой картинки (side×side×3) по сдвигам Frame.move того же размера: точка берётся со сдвигом и размывается вдоль
    отрезка — ближняя к ней половина весит больше. Шагов столько, сколько берёт игра, — до 15, ровно по отрезку: оттого у ярких
    осколков в волне видны отдельные копии. light — та же картинка, где яркое ещё не срезано до белого: игра размывает её до этого.
    long — размытие не длиннее стольких единиц сдвига; step — не больше стольких единиц игры между копиями: камера съёмки ближе камеры игры,
    и у длинного размытия пятнадцать копий стояли бы порознь, гребёнкой. Нетронутые точки остаются прежними."""
    side = len(picture)
    px = WIDE * BENT * side / (2 * HALF * camera.dist)          # точек кадра в единице сдвига
    on = np.flatnonzero(np.abs(move).reshape(-1, 4).max(1) > 1e-3)
    m = np.nan_to_num(move.reshape(-1, 4)[on]).astype(np.float32)
    if long:
        m[:, 2:] *= np.minimum(1.0, long / np.maximum(np.linalg.norm(m[:, 2:], axis=1), 1e-6))[:, None]
    count = np.minimum(STEPS, 1 + np.linalg.norm(m[:, 2:], axis=1) * 20).astype(np.int64)
    m = m * np.concatenate([px, px]).astype(np.float32)
    if step:
        count = np.maximum(count, np.ceil(np.linalg.norm(m[:, 2:], axis=1) * (2 * HALF * camera.dist / side / step))).astype(np.int64)
    y, x = (on // side + m[:, 1]).astype(np.float32), (on % side + m[:, 0]).astype(np.float32)
    flat = (picture if light is None else light).reshape(-1, 3).astype(np.float32)
    total, weight = np.zeros((len(on), 3), np.float32), np.zeros(len(on), np.float32)
    for i in range(int(count.max(initial=0))):
        k = np.flatnonzero(count > i)
        r = ((i + 0.5) / count[k]).astype(np.float32)
        u, v = np.clip(x[k] + m[k, 2] * r, 0, side - 1), np.clip(y[k] + m[k, 3] * r, 0, side - 1)
        a, b = np.minimum(u.astype(np.int64), side - 2), np.minimum(v.astype(np.int64), side - 2)
        fu, fv, at = (u - a)[:, None], (v - b)[:, None], b * side + a
        total[k] += (1 - r)[:, None] * ((flat[at] * (1 - fu) + flat[at + 1] * fu) * (1 - fv) + (flat[at + side] * (1 - fu) + flat[at + side + 1] * fu) * fv)
        weight[k] += 1 - r
    out = picture.reshape(-1, 3).copy()
    out[on] = total / weight[:, None]
    return out.reshape(picture.shape)


class Closer:
    """Глубина кадра (side × side) для точек сетки, которая в k раз чаще."""

    def __init__(self, scene, side, k):
        self.scene, self.side, self.k = scene, side, k

    def __getitem__(self, pix):
        wide = self.side * self.k
        return self.scene[pix // wide // self.k * self.side + pix % wide // self.k]


FIRST = -100                                    # порядок размытия в миг удара: под всеми прозрачными слоями
DARKENS = 'Multiplicitive', 'MultiplicitiveBlend'      # так в файлах игры и написано
LUMA = 0.2126, 0.7152, 0.0722
OWN = 'PremultipliedAlphaBlend', 'Addablend', 'DownScaledAddablend'      # у этих способов цвет уже умножен на непрозрачность
LEAST = {'PremultipliedAlphaBlend': 0.003}      # а здесь движок отбрасывает и точки без непрозрачности: на записи боя синева молний Зикоатля обрезана ровно по рисунку
FINE = 2                                        # во сколько раз чаще точек кадра считаются свечение самого тела и лента следа
FINEST = 4                                      # …а тонкие линии (молнии) — до стольких
SCREEN = 2                                      # …а экран игры — во столько: 1792 единицы на 3480 точек, запись боя — на 3840
SMALL_TILE = 600                                # частица меньше стольких точек на прежней сетке считается на частой целиком
SPARE = 16                                      # из прозрачного берётся одна точка прежней сетки на столько
BY_ALPHA = 'AlphaBlend', 'AlphaBlendNoGI', 'ForegroundAlphaBlend'      # у этих способов видна сама непрозрачность: край ей нужен у́же
LINES = 1.0                                     # тонкое — чьи соседние точки разнятся сильнее, чем светят сами: линия у́же двух точек
VEINS = {'FresnelFactor', 'NormalTexToTbn'}      # светятся склоны рельефа: на мелком рисунке они сглажены, и прожилки камня гаснут
LONG = 10.0                                     # …у частиц длиннее стольких точек: искры и так ложатся целиком
MOST = 1_500_000                                # …и пока точек в проходе не больше стольких


class Frame:
    """Кадр, на который ложатся эффекты: цвет (линейный), глубина тела и пола; side — точек по стороне."""

    def __init__(self, colour, depth, camera, side, light, textures, body=None):
        """body — (вершины тела, треугольники): по ним видно, какая его часть светится (glow)."""
        self.colour, self.depth, self.camera, self.side, self.light, self.textures = colour, depth, camera, side, light, textures
        self.soft, self.moves, self.body = [], [], body
        self.sparks, self.blows = [], []                       # непрозрачное, что ждёт в soft, и размытия в миг удара
        self.fine = 1                                          # во сколько раз сетка сдвигов мельче кадра: искажает и узкая лента — FINE
        self.hidden = np.zeros(side * side, bool)              # где тело заслонил непрозрачный эффект
        self.extra = np.zeros((side * side, 3), np.float32)    # свет ярче белого: виден только сиянием вокруг
        self.lamp = None                                       # сколько в цвете кадра от ламп: их свет effects.dim не убавляет

    def add(self, passes, em, snap, fade=1.0, camera=None):
        """Проходы испускателя: непрозрачные — сразу (с глубиной), прозрачные — в очередь. fade — насколько эффект ещё виден
        (гаснет перед повторением); camera — своя у того, что осталось с прошлого круга петли."""
        camera = camera or self.camera
        camera.picture = self.colour
        for p in passes:
            if p.smears:                                       # размывает и то, что ещё не нарисовано: ждёт до finish
                self.blows.append((p, em, snap, fade, camera))
                continue
            f = p.shade(em, snap, camera, self.side, self.depth, self.light, self.textures)
            if f is None:
                continue
            if p.bends:
                grid = FINE if isinstance(p, Ribbon) else 1
                self.moves.append((f['pix'], f['front'], f['move'] * np.float32(fade), grid))
                self.fine = max(self.fine, grid)
                continue
            if fade < 1:
                if p.solid():
                    self._fading(f, fade)
                    continue
            seen = self.camera.lying(f['pix'], f['z'], self.side) if p.lit and p.mode.startswith(('Opaque', 'AlphaTest')) else None
            if p.solid():
                if seen is not None and seen.min(initial=1.0) < 0.99:      # за краем пятна света камень гаснет вместе с полом
                    out = seen < 0.99
                    self._fading({k: v[out] for k, v in f.items()}, seen[out])
                    f = {k: v[~out] for k, v in f.items()}
                q, z, c = f['pix'], f['front'], f['rgb'] + f['glow']
                order = np.lexsort((z, q))
                q, z, c = q[order], z[order], c[order]
                top = np.concatenate([[True], q[1:] != q[:-1]]) if len(q) else np.zeros(0, bool)
                q, z, c = q[top], z[top], c[top]
                near = z < self.depth[q] + 0.35
                self.colour[q[near]] = c[near]
                self.depth[q[near]] = z[near]
                self.hidden[q[near]] = True
                continue
            a = f['a'] if p.lib.recipe < 3 else np.minimum(f['a'], 1.0)      # графы поднимают её и выше единицы; под таким слоем свет стал бы отрицательным
            if p.mode in DARKENS:                              # кадр умножается на цвет: то же, что чёрный слой, — настолько плотный, насколько цвет тёмный
                f = dict(f, a=a * (1.0 - np.clip(f['rgb'] @ np.float32(LUMA), 0.0, 1.0)), rgb=f['rgb'] * 0, glow=f['glow'] * 0)
                a = f['a']
            own = p.mode in OWN
            rgb = (f['rgb'] + f['glow']) * (1.0 if own else a[:, None])
            a = np.zeros_like(a) if p.mode == 'Additive' else a
            keep = (a > 0.002) | (rgb.max(1) > 0.002)
            tested = p.mode.startswith('AlphaTest')
            cut = p.cut if p.cut is not None else TEST if tested else 0
            if cut:
                keep &= f['a'] >= cut / 255.0
                if tested and WHOLE:                           # точка либо есть целиком, либо её нет; у тонкого — доля точки (_sieved)
                    rgb, a = f['rgb'] + f['glow'], f.get('part', np.ones_like(a))
            if seen is not None:
                rgb, a = rgb * seen[:, None], a * seen
            self.soft.append({'pix': f['pix'][keep], 'z': f['z'][keep], 'front': f['front'][keep], 'rgb': rgb[keep] * np.float32(fade), 'a': a[keep] * np.float32(fade), 'order': p.order})
            if 'extra' in f:
                self.soft[-1]['extra'] = (f['extra'] * (np.float32(fade) if seen is None else seen[:, None] * np.float32(fade)))[keep]
            if tested:
                self.sparks.append(self.soft[-1])

    def _fading(self, f, fade):
        """Непрозрачная сетка, которая гаснет: ближняя её точка — просвечивающая."""
        q, z, c, fade = f['pix'], f['front'], f['rgb'] + f['glow'], np.broadcast_to(np.asarray(fade, np.float32), f['z'].shape)
        order = np.lexsort((z, q))
        q, z, c, fade = q[order], z[order], c[order], fade[order]
        top = np.concatenate([[True], q[1:] != q[:-1]]) if len(q) else np.zeros(0, bool)
        self.soft.append({'pix': q[top], 'z': z[top], 'front': z[top], 'rgb': c[top] * fade[top, None], 'a': fade[top], 'order': -1})

    def glow(self, parts):
        """Свечение самого тела, до прозрачных слоёв: parts — [(Glow, снимок)]. Глаза и прожилки тоньше точки кадра, поэтому
        свет считается в FINE раз чаще и сводится — иначе они мигали бы от кадра к кадру."""
        n, side = self.side, self.side * FINE
        deep = depth_map(self.camera.screen(self.body[0], side), self.body[1], side)
        total = np.zeros((n * n, 7), np.float32)               # видимый свет, свет сверх белого, сколько своего цвета убрано
        dim = None                                             # насколько убавлен свет съёмки (effects.dim); свет лампы он не трогает
        for p, snap in parts:
            f = p.shade(None, snap, self.camera, side, deep, self.light, self.textures)
            if f is not None:
                q = f['pix'] // side // FINE * n + f['pix'] % side // FINE
                white = np.minimum(f['glow'], 1.0)
                v = np.concatenate([white, f['glow'] - white, f['a'][:, None]], 1) * ~self.hidden[q][:, None]
                for c in range(7):
                    total[:, c] += np.bincount(q, v[:, c], n * n).astype(np.float32) / FINE ** 2
                if 'dim' in f:
                    dim = (0.0 if dim is None else dim) + np.bincount(q, f['dim'] * ~self.hidden[q], n * n).astype(np.float32) / FINE ** 2
        if dim is not None:
            own = 0.0 if self.lamp is None else self.lamp
            self.colour = (self.colour - own) * (1.0 - np.minimum(dim, 1.0))[:, None] + own
        self.colour = self.colour * (1.0 - np.minimum(total[:, 6:], 1.0)) + np.minimum(total[:, :3], 1.0)
        self.extra = total[:, 3:6]

    def _blown(self):
        """Размытия в миг удара: каждое — из всего непрозрачного кадра вместе с искрами и их светом ярче белого."""
        whole = self.colour + self.extra
        there = [(f, f['front'] < self.depth[f['pix']] + 0.35) for f in self.sparks]
        if there:
            lay(whole, [{'pix': f['pix'][on], 'z': f['z'][on], 'rgb': (f['rgb'] + f['extra'] if 'extra' in f else f['rgb'])[on], 'a': f['a'][on], 'order': f['order']} for f, on in there])
        for p, em, snap, fade, camera in self.blows:
            camera.picture = whole
            f = p.shade(em, snap, camera, self.side, self.depth, self.light, self.textures)
            if f is not None:
                a = f['a'] * np.float32(fade)
                self.soft.append({'pix': f['pix'], 'z': f['z'], 'front': f['front'], 'rgb': f['rgb'] * a[:, None], 'a': a, 'extra': f['extra'] * a[:, None], 'order': p.order})
        self.blows = []

    def finish(self):
        """Прозрачное, скрытое непрозрачным, — прочь; остальное — слоями."""
        if self.blows:
            self._blown()
        ready = []
        for f in self.soft:
            on = f['front'] < self.depth[f['pix']] + 0.35      # а порядок слоёв — по самим точкам
            ready.append(dict({k: v[on] for k, v in f.items() if k != 'order'}, order=f['order']))
        if ready:
            lay(self.colour, ready)
            some = self.extra.max(1) > 0                       # дым и пыль закрывают и то, что ярче белого
            for f in ready:
                if 'extra' in f:                               # …а тонкие молнии его добавляют
                    some[f['pix'][f['extra'].max(1) > 0]] = True
            if some.any():
                part = [(f, some[f['pix']]) for f in ready]
                lay(self.extra, [{'pix': f['pix'][m], 'z': f['z'][m], 'rgb': f['extra'][m] if 'extra' in f else f['rgb'][m] * 0, 'a': f['a'][m], 'order': f['order']} for f, m in part])
        self.soft, self.sparks = [], []
        return self.colour

    def move(self):
        """Сдвиги картинки по точкам кадра (сдвиг x y, размытие x y) — складываются — или None. При fine больше единицы сетка
        сдвигов во столько раз мельче кадра."""
        side, whole = self.side, None
        for grid in sorted({m[3] for m in self.moves}):
            wide = side * grid
            out = np.zeros((wide * wide, 4), np.float32)
            for pix, z, m, own in self.moves:
                if own == grid:
                    on = z < self.depth[pix // wide // grid * side + pix % wide // grid] + 0.35
                    for k in range(4):
                        out[:, k] += np.bincount(pix[on], m[on, k], len(out)).astype(np.float32)
            n = self.fine // grid
            if n > 1:
                out = np.repeat(np.repeat(out.reshape(wide, wide, 4), n, 0), n, 1).reshape(-1, 4)
            whole = out if whole is None else whole + out
        return whole if whole is not None and np.abs(whole).max(initial=0.0) > 1e-3 else None
