# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Исполнитель графов эффектов игры: читает .mat и .fxgraph из файлов игры и считает их узлы в numpy.

Эффект в игре — это материал (.mat): список графов (.fxgraph) со значениями параметров. Граф — узлы (сложение, шум,
текстура, кривая …) и связи между ними; узел-выход пишет величину на своём этапе. Здесь нет ни одного графа игры: они
читаются из установленной игры при каждой съёмке, а программа знает только, что считает каждый вид узла.

Значение — пара (область, массив n×k): одно на всех, по частицам, по вершинам или по точкам кадра. Вид узла, которого
здесь нет, не роняет съёмку: граф с ним пропускается целиком и попадает в skipped — по нему видно, что дописать."""
import json
import math
import re

import numpy as np

UNI, PART, VERT, PIX = 0, 1, 2, 3
AXES = 'xyzw'
SHARE = '@share'                                # имя, под которым среди величин анимации (Env.lines) лежит её прошедшая доля
EPS = 1e-6

SIM_BASES = ('Setup', 'Lifetime', 'Lock', 'Emit', 'Update', 'Physic', 'Collision', 'Integrate', 'PostIntegrate', 'Write')
VERTEX_BASES = ('VertexInit', 'Animation', 'LocalTransform', 'WorldTransform', 'VertexOutput')
PIXEL_BASES = ('PixelInit', 'UVSetup', 'Texturing', 'PreLighting', 'Lighting', 'FogStage', 'PixelOutput')


def stages(bases, head=''):
    return [head + b + s for b in bases for s in ('_Init', '', '_Calc', '_Final')] if not head else \
           [head + b + s for b in bases for s in ('Init', '', 'Calc', 'Final')]


SIM_STAGES = stages(SIM_BASES, 'Particles')
VERTEX_STAGES = stages(VERTEX_BASES)
PIXEL_STAGES = stages(PIXEL_BASES)


class NoNode(Exception):
    """Вида узла здесь нет."""


class V:
    """Значение узла: область и массив n×k (n = 1 — одно на всех)."""
    __slots__ = ('d', 'a')

    def __init__(self, d, a):
        self.d = d
        self.a = a

    def __repr__(self):
        return 'V(%d, %s)' % (self.d, self.a.shape)


# ---------- кривые

class Curve:
    """Кривая параметра: точки (время, значение, вид наклона) и разброс."""

    def __init__(self, track):
        # кривая без единой точки — множитель, который не трогали (таких в графах игры шесть): единица, а не ноль
        none = 1.0 if track.get('points') == [] else 0.0
        pts = sorted(track.get('points') or [{'time': 0.0, 'value': none}], key=lambda p: p['time'])
        self.t = np.array([float(p.get('time', 0.0)) for p in pts])
        self.v = np.array([float(p.get('value', 0.0)) for p in pts])
        self.variance = float(track.get('variance') or 0.0)
        n = len(pts)
        self.const = n == 1 or bool(np.all(self.v == self.v[0]) and all((p.get('type') or p.get('mode')) != 'Custom' for p in pts))
        dt = np.diff(self.t) if n > 1 else np.zeros(0)
        slope = np.divide(np.diff(self.v), dt, out=np.zeros_like(dt), where=dt > 1e-9) if n > 1 else np.zeros(0)
        self.left, self.right = np.zeros(max(n - 1, 0)), np.zeros(max(n - 1, 0))   # наклоны в начале и в конце куска
        for i in range(n - 1):
            self.left[i] = self._tangent(pts, slope, i, i, 'right_dt')
            self.right[i] = self._tangent(pts, slope, i + 1, i, 'left_dt')
        self.dt = dt

    @staticmethod
    def _tangent(pts, slope, i, seg, key):
        kind = pts[i].get('type') or pts[i].get('mode') or 'Linear'
        if kind == 'Flat':
            return 0.0
        if kind.startswith('Custom'):                          # свой наклон: по сторонам или один на обе
            own = pts[i].get(key, pts[i].get('dt'))
            if own is not None:
                return float(own)
        if kind in ('Smooth', 'CustomSmooth'):                 # на концах кривой — полого: художники меняют там только способ, не числа
            if not 0 < i < len(pts) - 1:
                return 0.0
            span = pts[i + 1]['time'] - pts[i - 1]['time']
            return (pts[i + 1]['value'] - pts[i - 1]['value']) / span if span > 1e-9 else 0.0
        return slope[seg]

    def at(self, time):
        """Значение без разброса; time — массив любого вида."""
        if self.const or len(self.t) == 1:
            return np.full(np.shape(time), self.v[0])
        x = np.clip(time, self.t[0], self.t[-1])
        i = np.clip(np.searchsorted(self.t, x, side='right') - 1, 0, len(self.dt) - 1)
        h = self.dt[i]
        s = np.divide(x - self.t[i], h, out=np.ones_like(np.asarray(x, float)), where=h > 1e-9)
        a, b, m0, m1 = self.v[i], self.v[i + 1], self.left[i] * h, self.right[i] * h
        s2, s3 = s * s, s * s * s
        return a * (2 * s3 - 3 * s2 + 1) + m0 * (s3 - 2 * s2 + s) + b * (3 * s2 - 2 * s3) + m1 * (s3 - s2)


# ---------- случайные числа и шум (свои: игре важен только их разброс)

def _mix(x, y, z):
    """Три числа uint32 → три перемешанных uint32 (PCG3D, Jarzynski и Olano, JCGT 2020)."""
    m = np.uint32(1664525)
    c = np.uint32(1013904223)
    with np.errstate(over='ignore'):
        x, y, z = x * m + c, y * m + c, z * m + c
        x = x + y * z
        y = y + z * x
        z = z + x * y
        x, y, z = x ^ (x >> np.uint32(16)), y ^ (y >> np.uint32(16)), z ^ (z >> np.uint32(16))
        x = x + y * z
        y = y + z * x
        z = z + x * y
    return x, y, z


def hash3(a):
    """n×3 любых чисел → n×3 случайных в [0, 1): одинаковым числам — одинаковые ответы."""
    b = np.ascontiguousarray(a, np.float32).view(np.uint32)
    out = _mix(b[:, 0].copy(), b[:, 1].copy(), b[:, 2].copy())
    return np.stack(out, 1).astype(np.float64) / 4294967296.0


def hash_cell(ix, iy, iz):
    """Случайная тройка узла целой сетки."""
    out = _mix(ix.astype(np.int64).astype(np.uint32), iy.astype(np.int64).astype(np.uint32), iz.astype(np.int64).astype(np.uint32))
    return np.stack(out, -1).astype(np.float64) / 4294967296.0


def _corners(p):
    base = np.floor(p)
    f = p - base
    w = f * f * (3.0 - 2.0 * f)
    for i in range(8):
        o = np.array([i & 1, (i >> 1) & 1, (i >> 2) & 1], float)
        c = base + o
        yield c, f - o, np.prod(np.where(o > 0, w, 1.0 - w), axis=1)


def perlin(p):
    """Шум Перлина в точках n×3, 0…1 со средним 0.5."""
    total = np.zeros(len(p))
    for c, d, w in _corners(p):
        g = hash_cell(c[:, 0], c[:, 1], c[:, 2]) - 0.5
        g /= np.linalg.norm(g, axis=1, keepdims=True) + 1e-9
        total += (g * d).sum(1) * w
    return total / math.sqrt(3.0) + 0.5


def value_noise(p, channels=1):
    """Шум значений в точках n×3, 0…1."""
    total = np.zeros((len(p), channels))
    for c, _d, w in _corners(p):
        total += hash_cell(c[:, 0], c[:, 1], c[:, 2])[:, :channels] * w[:, None]
    return total


# ---------- кватернионы (x, y, z, w) и матрицы (строки — образы осей, вектор слева)

def quat_mul(a, b):
    """Сначала поворот b, потом a."""
    av, aw, bv, bw = a[:, :3], a[:, 3:4], b[:, :3], b[:, 3:4]
    return np.concatenate([aw * bv + bw * av + np.cross(av, bv), aw * bw - (av * bv).sum(1, keepdims=True)], 1)


def quat_rotate(v, q):
    t = 2.0 * np.cross(q[:, :3], v)
    return v + q[:, 3:4] * t + np.cross(q[:, :3], t)


def quat_conj(q):
    return np.concatenate([-q[:, :3], q[:, 3:4]], 1)


def quat_axis(axis, angle):
    n = np.linalg.norm(axis, axis=1, keepdims=True)
    a = np.divide(axis, n, out=np.zeros_like(axis), where=n > 1e-9)
    return np.concatenate([a * np.sin(angle * 0.5), np.cos(angle * 0.5) * np.ones_like(a[:, :1])], 1)


def quat_between(a, b):
    """Кратчайший поворот из направления a в направление b."""
    a, b = unit(a), unit(b)
    a, b = np.broadcast_arrays(a, b)
    w = 1.0 + (a * b).sum(1, keepdims=True)
    axis = np.cross(a, b)
    back = w[:, 0] < 1e-6
    if back.any():
        side = np.cross(a[back], np.where(np.abs(a[back][:, :1]) < 0.9, [[1.0, 0, 0]], [[0, 1.0, 0]]))
        axis = axis.copy()
        axis[back] = side
        w = w.copy()
        w[back] = 0.0
    q = np.concatenate([axis, w], 1)
    return q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)


def quat_slerp(a, b, t):
    d = (a * b).sum(1, keepdims=True)
    b = np.where(d < 0, -b, b)
    d = np.clip(np.abs(d), 0.0, 1.0)
    w = np.arccos(d)
    s = np.sin(w)
    near = s < 1e-5
    ka = np.where(near, 1 - t, np.sin((1 - t) * w) / np.where(near, 1, s))
    kb = np.where(near, t, np.sin(t * w) / np.where(near, 1, s))
    q = a * ka + b * kb
    return q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)


def quat_rows(q):
    """n×4 → n×9: строки — куда поворот переводит оси x, y, z."""
    n = len(q)
    return np.concatenate([quat_rotate(np.tile(e, (n, 1)), q) for e in np.eye(3)], 1)


def quat_of(rows):
    """Обратное к quat_rows: строки 3×3 — куда поворот переводит оси → кватернион (x, y, z, w), w ≥ 0."""
    m = np.asarray(rows, float).reshape(3, 3).T
    k = np.array([[m[0, 0] - m[1, 1] - m[2, 2], 0, 0, 0], [m[0, 1] + m[1, 0], m[1, 1] - m[0, 0] - m[2, 2], 0, 0],
                  [m[0, 2] + m[2, 0], m[1, 2] + m[2, 1], m[2, 2] - m[0, 0] - m[1, 1], 0],
                  [m[2, 1] - m[1, 2], m[0, 2] - m[2, 0], m[1, 0] - m[0, 1], m[0, 0] + m[1, 1] + m[2, 2]]])
    q = np.linalg.eigh(k)[1][:, -1]
    return -q if q[3] < 0 else q


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)


def by_matrix(v, m):
    """Вектор-строка на матрицу из строк."""
    m = m.reshape(-1, 3, 3)
    return v[:, :1] * m[:, 0] + v[:, 1:2] * m[:, 1] + v[:, 2:3] * m[:, 2]


# ---------- формулы узлов

def smooth_step(x, center, steep):
    """Кривая вокруг center: steep 0 — прямая, 1 — ступень. center бывает и вне 0…1: тогда середины кривая не достигает."""
    p = np.clip(2.0 / np.maximum(1e-3, 1.0 - steep) - 1.0, -1e5, 1e5)
    c = np.where(np.abs(center) < 1e-6, 1e-6, np.where(np.abs(center - 1.0) < 1e-6, 1.0 - 1e-6, center))
    with np.errstate(all='ignore'):
        low = c * np.power(np.clip(np.minimum(c, x) / c, 0, 1), p)
        high = (1 - c) * np.power(np.clip((1 - np.maximum(c, x)) / (1 - c), 0, 1), p)
    return (1 - c) - high + low


def ramp_norm(value, center):
    c = np.clip(center, 1e-3, 1 - 1e-3)
    flip = c >= 0.5
    v, m = np.where(flip, 1 - value, value), np.where(flip, 1 - c, c)
    r = v / np.maximum(1e-5, (2 * m) ** 2 * (1 - v) + v)
    return np.where(flip, 1 - r, r)


LUMA = np.array([[0.299, 0.587, 0.114]])


def turn_hue(hue, sat, bright, rgb):
    """Цвет: поворот вокруг серой оси на hue градусов, насыщенность и яркость (0.5 — без изменений)."""
    a = np.radians(hue)
    k = 1.0 / math.sqrt(3.0)
    c, s = np.cos(a), np.sin(a)
    axis = np.full((1, 3), k)
    turned = rgb * c + np.cross(axis, rgb) * s + axis * (rgb * axis).sum(1, keepdims=True) * (1 - c)
    grey = (turned * LUMA).sum(1, keepdims=True)
    out = grey + (turned - grey) * (2.0 * sat)
    return out + (2.0 * bright - 1.0)


def rgb_hsv(c):
    m, lo = c.max(1), c.min(1)
    d = m - lo
    safe = np.where(d > 1e-10, d, 1)
    h = np.where(m == c[:, 0], ((c[:, 1] - c[:, 2]) / safe) % 6, np.where(m == c[:, 1], (c[:, 2] - c[:, 0]) / safe + 2, (c[:, 0] - c[:, 1]) / safe + 4)) / 6
    return np.stack([np.where(d > 1e-10, h, 0), d / np.maximum(m, 1e-10), m], 1)


def hsv_rgb(c):
    k = np.abs((c[:, :1] * 6 + np.array([[0.0, 4.0, 2.0]])) % 6 - 3) - 1
    return c[:, 2:3] * (1 + (np.clip(k, 0, 1) - 1) * c[:, 1:2])


def turn2(angle, uv):
    c, s = np.cos(angle), np.sin(angle)
    return np.concatenate([c * uv[:, :1] + s * uv[:, 1:2], c * uv[:, 1:2] - s * uv[:, :1]], 1)


def tbn_of(x, y, scale):
    xy = (2.0 * np.concatenate(np.broadcast_arrays(x[:, :1], y[:, :1]), 1) - 1.0) * scale
    return np.concatenate([xy, np.sqrt(np.maximum(1.0 - (xy * xy).sum(1, keepdims=True), 0.0))], 1)


def add_tbn(a, b, ka, kb):
    xy = a[:, :2] * ka + b[:, :2] * kb
    return np.concatenate([xy, np.sqrt(np.maximum(1.0 - (xy * xy).sum(1, keepdims=True), 0.0))], 1)


def falloff(dist, radius, factor):
    """Сила взрыва на расстоянии: на radius остаётся доля factor."""
    f = np.clip(factor, 1e-4, 1 - 1e-4)
    r2 = np.maximum(radius, 1e-3) ** 2
    return r2 / (dist * dist * (1 / f - 1) + r2)


def _full(a, n):
    return np.broadcast_to(a, (n, a.shape[1])) if len(a) == 1 and n > 1 else a


def _spin(v, axis, angle):
    n = max(len(v), len(axis), len(angle))
    v, axis, angle = _full(v, n), _full(axis, n), _full(angle, n)
    return quat_rotate(v, quat_axis(axis, angle))


# ---------- таблица узлов: вид → (входы «имя:размер», формула); N — размер по цифре в имени вида

OPS, SOURCES = {}, {}


def op(names, args=''):
    spec = [(a.split(':')[0], a.split(':')[1] if ':' in a else '1') for a in args.split()]

    def reg(f):
        for n in names.split():
            OPS[n] = (spec, f)
        return f
    return reg


def source(names):
    def reg(f):
        for n in names.split():
            SOURCES[n] = f
        return f
    return reg


def simple(table):
    for names, args, f in table:
        op(names, args)((lambda g: lambda run, n, *a: g(*a))(f))


def _div(a, b):
    b = np.where(np.abs(b) < 1e-20, 1e-20, b)
    return a / b


def _pow(a, b):
    """Степень в игре берут от числа без знака: маска по углу взгляда считает угол отрицательным."""
    with np.errstate(all='ignore'):
        return np.nan_to_num(np.power(np.maximum(np.abs(a), 1e-7), b), nan=0.0, posinf=1e10)


simple([
    ('Add', 'a:N b:N', lambda a, b: a + b), ('Subtract', 'a:N b:N', lambda a, b: a - b),
    ('MultiplyAdd', 'a b c', lambda a, b, c: a * b + c), ('Divide', 'a:N b:N', _div), ('Max', 'a:N b:N', np.maximum), ('Min', 'a:N b:N', np.minimum),
    ('Fmod', 'a:N b:N', lambda a, b: np.fmod(a, np.where(b == 0, 1, b))),
    ('Abs', 'input:N', np.abs), ('Negate', 'input:N', np.negative), ('OneMinus', 'input:N', lambda a: 1.0 - a),
    ('Saturate', 'input:N', lambda a: np.clip(a, 0.0, 1.0)), ('Sign', 'input:N', np.sign), ('Floor', 'input:N', np.floor),
    ('Ceil', 'input:N', np.ceil), ('Round', 'input:N', np.round), ('Truncate', 'input:N', np.trunc),
    ('Frac', 'input:N', lambda a: a - np.floor(a)), ('Sine', 'input', np.sin), ('Cosine', 'input', np.cos),
    ('Sqrt', 'input', lambda a: np.sqrt(np.maximum(a, 0.0))), ('Power', 'base exp', _pow),
    ('Dummy', 'in_value:N', lambda a: a), ('FieldDummy', 'in_value:3', lambda a: a), ('DummyBool DummyUInt', 'in_value', lambda a: a),
    ('Clamp', 'input iMin iMax', lambda x, a, b: np.minimum(np.maximum(x, a), b)),
    ('Normalize3', 'input:3', unit), ('Normalize4', 'input:4', unit), ('Multiply3x3', 'a:9 b:9', lambda a, b: (a.reshape(-1, 3, 3) @ b.reshape(-1, 3, 3)).reshape(-1, 9)),
    ('Length3', 'vec:3', lambda v: {'len': np.linalg.norm(v, axis=1, keepdims=True)}),
    ('DotProduct3', 'a:3 b:3', lambda a, b: (a * b).sum(1, keepdims=True)), ('CrossProduct3', 'a:3 b:3', np.cross),
    ('Luminance', 'input:3', lambda c: {'lum': (_wide(c, 3) * LUMA).sum(1, keepdims=True)}),
    ('GrayScale', 'in_color:3', lambda c: np.repeat((_wide(c, 3) * [[0.222, 0.707, 0.071]]).sum(1, keepdims=True), 3, 1)),
    ('AddUInt', 'a b', lambda a, b: a + b), ('SubtractUInt', 'a b', lambda a, b: np.where(a >= b, a - b, a - b + 4294967296.0)),
    ('DivideUInt', 'a b', lambda a, b: np.where(b > 0, np.floor(a / np.maximum(b, 1)), 0.0)),
    ('ModUInt', 'a b', lambda a, b: np.where(b > 0, np.mod(a, np.maximum(b, 1)), 0.0)), ('MaxUInt', 'a b', np.maximum),
    ('EqualsUInt', 'a b', lambda a, b: a == b), ('GreaterThanUInt GreaterThan', 'a b', lambda a, b: a > b),
    ('LessThanUInt LessThan', 'a b', lambda a, b: a < b), ('And', 'a b', lambda a, b: _yes(a) & _yes(b)),
    ('Or', 'a b', lambda a, b: _yes(a) | _yes(b)), ('XOr', 'a b', lambda a, b: _yes(a) ^ _yes(b)), ('Not', 'a', lambda a: ~_yes(a)),
    ('SigmoidCurve', 'input center steepness', lambda x, c, s: 1.0 / (1.0 + np.exp(np.clip((c - x) * s, -60, 60)))),
    ('SmoothStep', 'in_value center steepness', lambda x, c, s: {'out_value': smooth_step(x, c, s)}),
    ('CheapSmoothstep', 'min_value max_value value', lambda a, b, x: (lambda t: t * t * (3 - 2 * t))(np.clip(_div(x - a, b - a), 0, 1))),
    ('RampNorm', 'value center', lambda x, c: {'out_value': ramp_norm(x, c)}),
    ('FitRangeFromInput', 'value in_min in_max out_min out_max',
     lambda v, a, b, c, d: (v - a) * (d - c) / np.where(np.abs(b - a) > 0, b - a, 1.0) + c),
    ('MakeQuat', 'axis:3 angle', lambda a, g: {'quat': quat_axis(*_even(a, g))}),
    ('MultiplyQuat', 'a:4 b:4', lambda a, b: {'quat': quat_mul(*_even(a, b))}),
    ('InverseQuat', 'in_quat:4', lambda q: {'out_quat': quat_conj(q)}),
    ('RotateVecByQuat', 'in_vec:3 quat:4', lambda v, q: {'out_vec': quat_rotate(*_even(_wide(v, 3), q))}),
    ('QuatSLerp', 'a:4 b:4 alpha', lambda a, b, t: quat_slerp(*_even(a, b, np.clip(t, 0, 1)))),
    ('GetQuatFromTwoVecs', 'from_vec:3 to_vec:3', lambda a, b: {'quat': quat_between(*_even(a, b))}),
    ('MakeAngularVelocity', 'axis:3 angle', lambda a, g: {'angular_velocity': np.where(np.linalg.norm(a, axis=1, keepdims=True) > 1e-3, unit(a) * g, 0.0)}),
    ('RowsToFloat3x3', 'row0:3 row1:3 row2:3', lambda a, b, c: {'mat': np.concatenate(_even(_wide(a, 3), _wide(b, 3), _wide(c, 3)), 1)}),
    ('Float3x3ToRows', 'mat:9', lambda m: {'row0': m[:, :3], 'row1': m[:, 3:6], 'row2': m[:, 6:]}),
    ('Compose3x3', 'rotation_quat:4 scale:3', lambda q, s: (lambda r, k: r * np.repeat(_wide(k, 3), 3, 1))(*_even(quat_rows(q), s))),
    ('Inverse3x3', 'in_matrix:9', lambda m: {'out_matrix': _invert(m)}),
    ('TransposeMatrix', 'input:9', lambda m: m.reshape(-1, 3, 3).transpose(0, 2, 1).reshape(-1, 9)),
    ('Transform', 'input:3 inmatrix:9', lambda v, m: by_matrix(*_even(_wide(v, 3), m))),
    ('TransformFromDecomposed', 'input:3 rotation:4 scale:3 translation:3',
     lambda v, q, s, t: (lambda v, q, s, t: quat_rotate(v * s, q) + t)(*_even(_wide(v, 3), q, _wide(s, 3), _wide(t, 3)))),
    ('TransformFromDecomposedInverse', 'input:3 rotation:4 scale:3 translation:3',
     lambda v, q, s, t: (lambda v, q, s, t: quat_rotate(v + t, q) * s)(*_even(_wide(v, 3), q, _wide(s, 3), _wide(t, 3)))),      # обратные величины узел получает готовыми
    ('InverseMass', 'mass scale:3', lambda m, s: {'inverse_mass': np.where(m > 1e-9, _div(np.ones_like(m), np.abs(m * np.prod(_wide(s, 3), axis=1, keepdims=True))), 0.0)}),
    ('InverseTensor', 'factor inverse_mass size', lambda f, m, s: f * 2.5 * m / np.maximum(s * s, 1e-4)),
    ('ScaleSphereSize', 'size scale:3', lambda s, k: s * np.cbrt(np.abs(np.prod(_wide(k, 3), axis=1, keepdims=True)))),
    ('InverseSquareFalloff', 'distance falloff_distance falloff_factor', falloff),
    ('MakePlane', 'surface_normal:3 position:3', lambda n, p: {'plane': (lambda n, p: np.concatenate([n, -(n * p).sum(1, keepdims=True)], 1))(*_even(unit(n), p))}),
    ('MovePlane', 'plane:4 offset', lambda p, o: {'plane': (lambda p, o: np.concatenate([p[:, :3], p[:, 3:] - o], 1))(*_even(p, o))}),
    ('ClosestPointOnPlane', 'in_point:3 plane:4', lambda x, p: x - ((x * p[:, :3]).sum(1, keepdims=True) + p[:, 3:]) * p[:, :3]),
    ('GetPlaneNormal', 'plane:4', lambda p: {'normal': p[:, :3]}),
    ('Hash33Stable Hash3i3fStable Noise33', 'pos:3', lambda p: {'noise': hash3(_wide(p, 3))}),
    ('Hash2', 'plane_point:2', lambda p: {'hash': hash3(np.concatenate([_wide(p, 2), p[:, :1] * 0 + 0.5], 1))[:, :2]}),
    ('HashUInt11', 'input', lambda a: hash3(np.concatenate([a, a * 0 + 7.0, a * 0 + 3.0], 1))[:, :1]),
    ('PerlinNoise31', 'pos:3', lambda p: {'val': perlin(_wide(p, 3).astype(float))[:, None]}),
    ('Noise31', 'pos:3', lambda p: {'noise': value_noise(_wide(p, 3).astype(float))}),
    ('EvolvingNoise21', 'uv:2 time', lambda u, t: {'val': perlin(np.concatenate(_even(_wide(u, 2), t), 1).astype(float))[:, None]}),
    ('EvolvingNoise23', 'uv:2 time', lambda u, t: {'val': value_noise(np.concatenate(_even(_wide(u, 2), t), 1).astype(float), 3)}),
    ('BitcastUIntToFloat', 'input', lambda a: a), ('Float2ToCoords', 'input:2', lambda a: {'x': a[:, :1], 'y': a[:, -1:]}),
    ('Float3ToCoords', 'input:3', lambda a: {'x': a[:, :1], 'y': _wide(a, 3)[:, 1:2], 'z': a[:, -1:]}),
    ('RgbToHsv', 'RGB:3', lambda c: {'HSV': rgb_hsv(_wide(c, 3))}), ('HsvToRgb', 'HSV:3', lambda c: {'RGB': hsv_rgb(_wide(c, 3))}),
    ('ArcTan2', 'input:2', lambda a: np.arctan2(_wide(a, 2)[:, 1:2], _wide(a, 2)[:, :1])),
    ('RemapHueInput', 'hue saturation brightness color_map:3', lambda h, s, b, c: turn_hue(h, s, b, _wide(c, 3))),
    ('Vibrance', 'val color:3', lambda v, c: {'emission': np.power(np.clip(3 * v * v - 2 * v ** 3, 0, 1), 1.0 / (c + 1e-6))}),
    ('Rotate', 'angle in_uv:2', lambda a, u: {'out_uv': turn2(a, _wide(u, 2))}),
    ('Rotate3', 'angle:3 in_pos:3', lambda a, p: {'out_pos': (lambda a, p: _spin(p, a, np.linalg.norm(a, axis=1, keepdims=True)))(*_even(_wide(a, 3), _wide(p, 3)))}),
    ('MakeLine2', 'point0:2 point1:2 value', lambda p, q, x: _on_line(*_even(_wide(p, 2), _wide(q, 2), x))),
    ('CoordsToFloat3', 'x y z', lambda x, y, z: np.concatenate(_even(x, y, z), 1)),
    ('NormalizeTBN', 'in_tbn_basis:9', lambda m: {'out_tbn_basis': np.concatenate([unit(m[:, :3]), -unit(m[:, 3:6]), unit(m[:, 6:])], 1)}),
    ('GetRayEdgeFactor', 'surface_normal:3 view_dir:3 ray_dir:3', lambda n, v, r: {'ray_edge_factor': ray_edge(*_even(_wide(n, 3), _wide(v, 3), _wide(r, 3)))}),
    ('RadiusToPolarNorm', 'radius:2', lambda r: {'polar': (lambda r: np.stack([np.hypot(r[:, 0], r[:, 1]), np.arctan2(r[:, 1], r[:, 0]) / (2 * math.pi) + 0.5], 1))(_wide(r, 2))}),
    ('NormalTexToTbnInput', 'scale x y', lambda s, x, y: {'tbn_normal': tbn_of(x, y, s)}),
    ('CombineTbnNormalsFromInput', 'scale1 scale2 tbn_normal1:3 tbn_normal2:3', lambda a, b, n, m: {'tbn_normal': add_tbn(n, m, a, b)}),
    ('RGBToTbn', 'rgb_vec:3', lambda c: {'tbn_vec': c * 2 - 1}),
    ('NormalVarianceToRoughness', 'glossiness_in', lambda g: {'glossiness_out': g}),
    ('FixNormalTBN', 'normal_tbn_basis:9', lambda m: {'fixed_tbn_basis': m * [[1, 1, 1, -1, -1, -1, 1, 1, 1]]}),
    ('FieldUvFromFloat2', 'uv:2', lambda u: {'uv_field': np.concatenate([u[:, :1], u[:, :1] * 0 + 1, u[:, :1] * 0, u[:, 1:2], u[:, :1] * 0, u[:, :1] * 0 + 1], 1)}),
    ('FieldUvScaleMove', 'in_uv_field:6 scale:2 offset:2', lambda f, s, o: {'out_uv_field': _field_move(f, _wide(s, 2), _wide(o, 2))}),
    ('FieldDissolve', 'value:3 alpha:3', lambda v, a: {'res_field': _field_dissolve(*_even(v, a))}),
    ('FieldLinearToSpherical', 'linear_field:3', lambda f: {'sphere_field': _field_sphere(f)}),
    ('FieldToTbnNormalYFix', 'value:3 height_mult', lambda f, h: {'tbn_normal': unit(np.concatenate(_even(-f[:, 1:2] * h, f[:, 2:3] * h, f[:, :1] * 0 + 1), 1)), 'height': f[:, :1]}),
])


def _yes(a):
    return a if a.dtype == bool else a != 0


def _on_line(p, q, x):
    """Значение в x на прямой через две точки."""
    return p[:, 1:] + _div(q[:, 1:] - p[:, 1:], q[:, :1] - p[:, :1]) * (x - p[:, :1])


def ray_edge(n, view, ray):
    """Насколько точка луча-трубки смотрит на зрителя: 1 — середина луча, 0 — его край. Взгляд считают поперёк луча, а на торцах,
    где нормаль идёт вдоль него, — как есть."""
    facing = lambda v: np.clip(-(n * v).sum(1, keepdims=True), 0.0, 1.0)
    round_ = lambda c: 1.0 - np.sqrt(1.0 - c * c)
    across = view - ray * (view * ray).sum(1, keepdims=True)
    end = np.clip((n * ray).sum(1, keepdims=True) ** 2, 0.0, 1.0)
    return round_(facing(unit(across))) * (1.0 - end) + round_(facing(view)) * end


def _wide(a, k):
    """Одно число на все k составляющих, лишние — прочь."""
    return a if a.shape[1] == k else np.repeat(a, k, 1) if a.shape[1] == 1 else a[:, :k] if a.shape[1] > k else \
        np.concatenate([a, np.zeros((len(a), k - a.shape[1]), a.dtype)], 1)


def _even(*arrays):
    """Все массивы одной длины."""
    n = max(len(a) for a in arrays)
    return [_full(a, n) for a in arrays]


def _invert(m):
    a = m.reshape(-1, 3, 3)
    r0, r1, r2 = np.cross(a[:, 1], a[:, 2]), np.cross(a[:, 2], a[:, 0]), np.cross(a[:, 0], a[:, 1])
    det = (a[:, 0] * r0).sum(1)
    det = np.where(np.abs(det) < 1e-30, 1e-30, det)
    return (np.stack([r0, r1, r2], 2) / det[:, None, None]).reshape(-1, 9)


# поле — величина и её наклон по u и v: по нему игра строит рельеф капли

def _field_mul(a, b):
    return np.concatenate([a[:, :1] * b[:, :1], a[:, :1] * b[:, 1:] + b[:, :1] * a[:, 1:]], 1)


def _field_move(f, scale, offset):
    f, scale, offset = _even(f, scale, offset)
    u, v = f[:, :3] * scale[:, :1], f[:, 3:] * scale[:, 1:2]
    return np.concatenate([u[:, :1] + offset[:, :1], u[:, 1:], v[:, :1] + offset[:, 1:2], v[:, 1:]], 1)


def _field_dissolve(value, alpha):
    eps = 1e-2
    a = alpha[:, :1]
    inv = 1.0 / np.maximum(a, eps)
    steep = np.concatenate([inv, np.where(a > eps, -inv * inv * alpha[:, 1:], 0.0)], 1)
    one = np.array([[1.0, 0.0, 0.0]], value.dtype)
    low = value - one
    res = _field_mul(np.where(low[:, :1] < 0, low, 0.0), steep) + one
    res = res - np.where(a < eps, (one * eps - alpha) / eps * 2.0, 0.0)
    return np.where(res[:, :1] < 0, np.array([[-1e-5, 0.0, 0.0]], value.dtype), res)


def _field_sphere(f):
    g = f[:, 1:] / (np.linalg.norm(f[:, 1:], axis=1, keepdims=True) + 1e-5)
    one = np.array([[1.0, 0.0, 0.0]], f.dtype)
    c = one - np.concatenate([f[:, :1], g], 1)
    s = one - _field_mul(c, c)
    r = np.sqrt(np.maximum(s[:, :1], 0.0))
    return np.concatenate([r, s[:, 1:] / (2 * r + 1e-5)], 1)


# ---------- узлы со своими параметрами

def number(node, i, default=0.0):
    ps = node['params']
    v = ps[i].get('value') if i < len(ps) else None
    return default if v is None else v


def _const(k, kind=float):
    def f(run, node):
        v = number(node, 0, None)
        if v is None:
            a = np.zeros((1, k))
        else:
            a = np.atleast_1d(np.asarray(v, float)).reshape(1, -1)
        if kind is bool:
            a = a != 0
        return V(UNI, a if kind is bool else a.astype(run.dtype))
    return f


for _k, _names in ((1, 'ConstantFloat ConstantPixel ConstantVertex ConstantInt ConstantUInt'), (2, 'ConstantFloat2 ConstantPixel2 ConstantVertex2'),
                   (3, 'ConstantFloat3 ConstantPixel3 ConstantVertex3'), (4, 'ConstantFloat4 ConstantPixel4 ConstantVertex4')):
    source(_names)(_const(_k))
source('ConstantBool ConstantPixelBool')(_const(1, bool))
for _names, _v in (('Zero ZeroUInt', 0.0), ('One OneUInt', 1.0), ('Two TwoUInt', 2.0), ('Half', 0.5), ('Pi', math.pi), ('Tau', 2 * math.pi), ('Epsilon', EPS)):
    source(_names)((lambda v: lambda run, node: V(UNI, np.full((1, 1), v, run.dtype)))(_v))
source('True')(lambda run, node: V(UNI, np.ones((1, 1), bool)))
source('False IsTool')(lambda run, node: V(UNI, np.zeros((1, 1), bool)))
source('IsBlendModePremultipliedAlphaBlend')(lambda run, node: V(UNI, np.full((1, 1), getattr(run.env, 'mode', None) == 'PremultipliedAlphaBlend')))
source('Spline5 SplineGrayscale SplineColour')(lambda run, node: node['curves'])
source('InputTexture')(lambda run, node: {'out_texture': node['params'][0]})
source('FieldConst')(lambda run, node: V(UNI, np.array([[float(number(node, 0)), 0.0, 0.0]], run.dtype)))

op('AddConst', 'a:N')(lambda run, n, a: a + run.dtype(number(n, 0)))
op('SubtractConst', 'a:N')(lambda run, n, a: a - run.dtype(number(n, 0)))
op('MultiplyConst', 'a:N')(lambda run, n, a: a * run.dtype(number(n, 0)))
op('MultiplyIndirectLight', 'in_albedo:4')(lambda run, n, a: {'out_albedo': a})
op('FitRange', 'value')(lambda run, n, v: (lambda a, b, c, d: (v - a) * (d - c) / ((b - a) or 1.0) + c)(*(run.dtype(number(n, i, z)) for i, z in enumerate((0.0, 255.0, 0.0, 255.0)))))
op('NormalTexToTbn', 'x y')(lambda run, n, x, y: {'tbn_normal': tbn_of(x, y, run.dtype(number(n, 0, 1.0)))})
op('CombineTbnNormals', 'tbn_normal1:3 tbn_normal2:3')(lambda run, n, a, b: {'tbn_normal': add_tbn(a, b, run.dtype(number(n, 0, 1.0)), run.dtype(number(n, 1, 1.0)))})
op('RemapHue', 'color_map:3')(lambda run, n, c: turn_hue(number(n, 0), number(n, 1, 0.5), number(n, 2, 0.5), _wide(c, 3)).astype(run.dtype))


@op('RotateUV', 'angle in_uv:2')
def _rotate_uv(run, n, a, u):
    c = np.array([number(n, 0, [0.5, 0.5])], run.dtype)
    return {'out_uv': turn2(a, _wide(u, 2) - c) + c}


@op('ScaleUVMaya', 'in_uv:2 scale:2')
def _scale_uv(run, n, u, s):
    p = np.array(number(n, 0, [0.0, 0.0]), float)
    c = np.array([[p[0], 1.0 - p[1]]], run.dtype)
    return {'out_uv': (_wide(u, 2) - c) * _wide(s, 2) + c}


# ---------- выбор и смешивание: ненужная ветка не считается

LAZY = {}


def lazy(names):
    def reg(f):
        for n in names.split():
            LAZY[n] = f
        return f
    return reg


def _single(v):
    """Одно значение на всех — питоновское число, иначе None."""
    return v.a.flat[0] if v.d == UNI and v.a.size == 1 else None


SINCE = {n: 3 for n in ('SelectFloat4x4', 'SelectInt', 'Decompose4x4', 'AttachedBindTransform', 'SampleAlbedoTexture', 'SampleNormalTexture', 'SceneCollidersLineOfSight', 'EpkFloat', 'DynamicBool', 'DefineGroupSize16', 'Normalize4', 'Multiply3x3', 'VertexDeform',
                           'FixZPrepassPrecision', 'SceneColliderCollisionPlane', 'DynamicFloat4', 'Hash3i3fStable', 'SampleDispersedTexture')}      # узлы, разобранные позже: связки с меньшим recipe сняты без них


@lazy('SelectFloat4x4')
def _select_matrix(run, inst, key, k):
    return run.arg(inst, key, 'b' if _single(run.arg(inst, key, 'condition', 1)) else 'a', None)


@lazy('Decompose4x4')
def _decompose(run, inst, key, k):
    m = run.arg(inst, key, 'input', None)
    rows = np.asarray(m.a, float).reshape(-1, 4, 4)
    size = np.linalg.norm(rows[:, :3, :3], axis=2)
    turn = rows[:, :3, :3] / np.maximum(size, 1e-12)[:, :, None]
    return {'scale': V(m.d, size.astype(run.dtype)), 'position': V(m.d, rows[:, 3, :3].astype(run.dtype)), 'rotation_quat': V(m.d, np.array([quat_of(r) for r in turn], run.dtype))}


@lazy('SelectFloat SelectFloat2 SelectFloat3 SelectFloat4 SelectBool SelectUInt SelectInt')
def _select(run, inst, key, k):
    c = run.arg(inst, key, 'condition', 1)
    one = _single(c)
    if one is not None:
        return run.arg(inst, key, 'b' if one else 'a', k)
    d, (c, a, b) = run.same(c, run.arg(inst, key, 'a', k), run.arg(inst, key, 'b', k))
    return V(d, np.where(_yes(c), b, a))


@lazy('Lerp Lerp2 Lerp3 Lerp4')
def _lerp(run, inst, key, k):
    t = run.arg(inst, key, 'alpha', 1)
    one = _single(t)
    if one is not None and one in (0, 1):
        return run.arg(inst, key, 'b' if one else 'a', k)
    d, (t, a, b) = run.same(t, run.arg(inst, key, 'a', k), run.arg(inst, key, 'b', k))
    return V(d, a + (b - a) * t)


@lazy('Multiply Multiply2 Multiply3 Multiply4')
def _multiply(run, inst, key, k):
    a = run.arg(inst, key, 'a', k)
    if a.d == UNI and not np.any(a.a):
        return V(UNI, np.zeros((1, 1), run.dtype))
    b = run.arg(inst, key, 'b', k)
    d, (a, b) = run.same(a, b)
    return V(d, a * b)


@lazy('SelectChannel SelectFlag SelectChannel2 SelectChannel3')
def _channel(run, inst, key, k):
    i = run.arg(inst, key, 'index', 1)
    one = _single(i)
    kind = key[0]
    if kind == 'SelectChannel':
        v = run.arg(inst, key, 'input', 4)
        if one is not None:
            return V(v.d, _wide(v.a, 4)[:, [int(one)]]) if one < 4 else V(UNI, np.zeros((1, 1), run.dtype))
        d, (i, v) = run.same(i, v)
        v = np.concatenate([_wide(v, 4), np.zeros((len(v), 1), v.dtype)], 1)
        return V(d, np.take_along_axis(_full(v, len(i)), np.minimum(_full(i, len(v)), 4).astype(np.int64), 1))
    names = ['flag_%d' % j for j in range(4)] if kind == 'SelectFlag' else list('abcd')
    if one is None:
        raise NoNode(kind + ' по частицам')
    return run.arg(inst, key, names[int(one)], k) if one < 4 else V(UNI, np.zeros((1, 1), run.dtype))


@op('SetChannel', 'input:4 value index')
def _set_channel(run, n, v, x, i):
    v, x, i = _even(_wide(v, 4), x, i)
    return np.where(np.arange(4)[None] == i, x, v)


@op('SetFlag', 'flag_0 flag_1 flag_2 flag_3 value index')
def _set_flag(run, n, a, b, c, d, x, i):
    return {'output_%d' % j: np.where(i == j, _yes(x), _yes(f)) for j, f in enumerate((a, b, c, d))}


# ---------- кривые и текстуры

def _curve(run, node_curves, time, seed):
    out = []
    for c in node_curves:
        v = c.at(np.clip(time, 0.0, 1.0))
        if seed is not None and c.variance:
            v = v + (seed - 0.5) * 2.0 * c.variance
        out.append(v)
    return np.concatenate(_even(*out), 1).astype(run.dtype)


@lazy('SampleSpline5 SampleSpline5NoVariance SampleSplineGrayscale SampleSplineColour')
def _spline(run, inst, key, k):
    curves = run.raw(inst, key, 'track')
    time = run.arg(inst, key, 'time', 1)
    if key[0] == 'SampleSpline5' and any(c.variance for c in curves):
        d, (t, s) = run.same(time, run.arg(inst, key, 'random_seed', 1))
        return V(d, _curve(run, curves, t, s))
    return V(time.d, _curve(run, curves, time.a, None))


EMPTY = 'пусто'                                  # картинка, которую никто не назвал


def _picture(run, p):
    """Картинка по записи p. Ни граф, ни материал её не назвали — чёрная: на записи боя свечение статуи Зикоатля гаснет ровно тогда, когда при
    чёрном шуме; названная, но не прочитанная — None, а у связок с recipe 1 — и неназванная."""
    return run.env.texture(p.get('path'), p.get('srgb', False)) if p.get('path') or run.lib.recipe == 1 else EMPTY


def _texture_param(run, inst, key):
    return _picture(run, inst.param(key)[0])


EDGES = {'SamplerLinearWrapClampWrap': (False, True), 'SamplerLinearClamp': (True, True), 'SamplerLinearClampNoBias': (True, True), 'SamplerPointClamp': (True, True)}


def _edges(run, inst, key):
    """По каким осям за краем рисунка тянется его крайняя точка: (u, v); None — рисунок повторяется. Кольцо волны на земле
    читает одну полосу рисунка, а с повтором лучи тянулись бы из самой его середины. Правила с recipe 1 сняты с повтором."""
    names = [p['value'] for p in inst.param(key) if isinstance(p, dict) and isinstance(p.get('value'), str)]
    edges = EDGES.get(names[0]) if names else None
    return edges if edges and run.lib.recipe > 1 else None


def _look(run, tex, uv, d, lod=None, edges=None):
    if tex is None or tex is EMPTY:              # не прочиталась — серое поле
        return V(UNI, np.full((1, 4), 0.5 if tex is None else 0.0, run.dtype))
    return V(d, run.env.sample(run, tex, _wide(uv, 2), d, lod, *([edges] if edges else [])))


def _rgba(v):
    return {'rgba': v, 'color': v, 'r': V(v.d, v.a[:, :1]), 'g': V(v.d, v.a[:, 1:2]), 'b': V(v.d, v.a[:, 2:3]), 'a': V(v.d, v.a[:, 3:4])}


@lazy('SampleTexture')
def _sample(run, inst, key, k):
    uv = run.arg(inst, key, 'uv', 2)
    return _rgba(_look(run, _texture_param(run, inst, key), uv.a, uv.d, None, _edges(run, inst, key)))


@lazy('SampleTextureLod')
def _sample_level(run, inst, key, k):
    uv = run.arg(inst, key, 'uv', 2)
    return _rgba(_look(run, _texture_param(run, inst, key), uv.a, uv.d, _single(run.arg(inst, key, 'lod', 1)), _edges(run, inst, key)))


@lazy('SampleDispersedTexture')
def _sample_apart(run, inst, key, k):
    """Рисунок, чьи цвета разъехались: красный — на своём месте, зелёный — на полсдвига дальше, синий — на целый."""
    p, lod = run.raw(inst, key, 'tex'), _single(run.arg(inst, key, 'mip_level', 1))
    d, (uv, far) = run.same(run.arg(inst, key, 'uv', 2), run.arg(inst, key, 'uv_dispersion', 2))
    looks = [_look(run, _picture(run, p), _wide(uv, 2) + _wide(far, 2) * run.dtype(part), d, lod, _edges(run, inst, key)) for part in (0.0, 0.5, 1.0)]
    return {'dispersed_color': V(looks[0].d, np.concatenate([looks[c].a[:, c:c + 1] for c in range(3)] + [sum(v.a[:, 3:4] for v in looks) / run.dtype(3.0)], 1))}


@lazy('SampleTextureAtlas2')
def _sample_pair(run, inst, key, k):
    """Две картинки рядом в одном файле: rgba0 — левая половина (цвет), rgba1 — правая (блеск)."""
    uv, tex = run.arg(inst, key, 'uv', 2), _texture_param(run, inst, key)
    a = _wide(uv.a, 2) * run.dtype(1.0)
    a[:, 0] = a[:, 0] % 1.0 * 0.5
    return {'rgba%d' % n: _look(run, tex, a + np.array([[0.5 * n, 0.0]], run.dtype), uv.d) for n in range(2)}


@lazy('SampleInputTexture SampleInputTextureLod')
def _sample_input(run, inst, key, k):
    p = run.raw(inst, key, 'in_texture')
    uv = run.arg(inst, key, 'uv', 2)
    lod = _single(run.arg(inst, key, 'lod', 1)) if key[0].endswith('Lod') else None
    return _rgba(_look(run, _picture(run, p), uv.a, uv.d, lod, _edges(run, inst, key)))


def _ripple(run, uv, speed, freq, amount):
    """Дрожь рисунка волной по каждой оси."""
    d, (u, v, f, a) = run.same(uv, speed, freq, amount)
    x = u * f + _wide(v, 2) * run.dtype(run.env.time)
    return {'out_uv': V(d, u + np.concatenate([np.sin(x[:, :1]), np.cos(x[:, 1:2])], 1) * (a / np.maximum(f, run.dtype(1e-7))))}


@lazy('Muddle')
def _muddle_wave(run, inst, key, k):
    ps = inst.param(key)
    got = lambda i, d: run.uniform(ps[i].get('value') or d if len(ps) > i else d)
    return _ripple(run, run.arg(inst, key, 'in_uv', 2), got(0, [0.0, 0.0]), got(1, 0.0), got(2, 0.0))


@lazy('Muddle3')
def _muddle_surface(run, inst, key, k):
    """Дрожь поверхности: точка ходит волной по осям, а доля along — вдоль нормали."""
    ps = inst.param(key)
    freq, speed, size, along = (float((ps[i].get('value') if len(ps) > i else 0) or 0) for i in range(4))
    d, (pos, nrm) = run.same(run.arg(inst, key, 'in_pos', 3), run.arg(inst, key, 'normal', 3))
    s = np.sin(pos * run.dtype(freq) + run.dtype(run.env.time * speed))
    return {'out_pos': V(d, pos + (s * run.dtype(1 - along) + s.sum(1, keepdims=True) * nrm * run.dtype(along)) * run.dtype(size))}


@lazy('MuddleInput')
def _muddle_given(run, inst, key, k):
    return _ripple(run, run.arg(inst, key, 'in_uv', 2), run.arg(inst, key, 'uv_scale', 2), run.arg(inst, key, 'freq', 1), run.arg(inst, key, 'intensity', 1))


@lazy('MuddleTexFromInput')
def _muddle_flow(run, inst, key, k):
    p = inst.param(key)[0]
    d, (u, var, freq, scroll, amount) = run.same(run.arg(inst, key, 'in_uv', 2), run.arg(inst, key, 'flow_variance', 1), run.arg(inst, key, 'flow_frequency', 1),
                                                 run.arg(inst, key, 'flow_scroll', 2), run.arg(inst, key, 'flow_intensity', 1))
    t = _look(run, run.env.texture(p.get('path'), p.get('srgb', False)), u * freq + _wide(scroll, 2) * run.dtype(run.env.time) + var, d)
    return {'out_uv': V(d, u + (_wide(t.a, 4)[:, :2] - run.dtype(0.5)) * amount)}


@lazy('MuddleTex')
def _muddle(run, inst, key, k):
    ps = inst.param(key)
    amount = float((ps[4].get('value') if len(ps) > 4 else 0) or 0)
    uv = run.arg(inst, key, 'in_uv', 2)
    if not amount:
        return {'out_uv': uv}
    freq = float(ps[2].get('value', 1.0) if len(ps) > 2 else 1.0)
    scroll = np.array([ps[3].get('value') or [0.0, 0.0] if len(ps) > 3 else [0.0, 0.0]], run.dtype)
    d, (u, var) = run.same(uv, run.arg(inst, key, 'variance', 1))
    t = _look(run, run.env.texture(ps[0].get('path'), ps[0].get('srgb', False)), u * run.dtype(freq) + run.dtype(run.env.time) * scroll + var, d)
    return {'out_uv': V(d, u + (_wide(t.a, 4)[:, :2] - 0.5) * run.dtype(amount))}


def flip_uv(uv, size, frame):
    """Место кадра frame на листе size×size."""
    w, h = size[:, :1], size[:, 1:2]
    col, row = np.mod(frame, w), np.floor((frame + 0.5) / w)
    return np.concatenate([(np.clip(uv[:, :1], 0, 1) + col) / w, (np.clip(uv[:, 1:2], 0, 1) + row) / h], 1)


def _frames(frame, size):
    last = size[:, :1] * size[:, 1:2] - 1
    f = np.clip(frame, 0, 1) * last
    a = np.floor(f)
    return a, np.minimum(a + 1, last), f - a


@lazy('SampleFlipbookOnce2')
def _flipbook(run, inst, key, k):
    p = run.raw(inst, key, 'tex')
    tex = run.env.texture(p.get('path'), p.get('srgb', False))
    d, (uv, frame, size) = run.same(run.arg(inst, key, 'uv', 2), run.arg(inst, key, 'frame', 1), run.arg(inst, key, 'size', 2))
    uv, frame, size = _even(uv, frame, _wide(size, 2))
    a, b, w = _frames(frame, size)
    x = _look(run, tex, flip_uv(uv, size, a), d)
    if not np.any(w):
        return _rgba(x)
    return _rgba(V(d, x.a * (1 - w) + _look(run, tex, flip_uv(uv, size, b), d).a * w))


def _looped(frame, size):
    """Кадры по кругу: за последним — снова первый; целая часть frame — сколько кругов прошло."""
    count = size[:, :1] * size[:, 1:2]
    f = (frame - np.floor(frame)) * count
    a = np.minimum(np.floor(f), count - 1)
    return a, np.mod(a + 1, count), f - a


@lazy('SampleMotionVecFlipbookOnce2 SampleMotionVecFlipbookLooping2')
def _flipbook_moving(run, inst, key, k):
    links = inst.graph.links.get(key) or {}                  # второй картинки у огня нет: графу нужна только первая
    tex = [run.env.texture(p.get('path'), p.get('srgb', False)) if p else None for p in (run.raw(inst, key, n) if n in links else None for n in ('color1_tex', 'color2_tex', 'motion_vec_tex'))]
    d, (uv, frame, size, amount) = run.same(run.arg(inst, key, 'uv', 2), run.arg(inst, key, 'frame', 1), run.arg(inst, key, 'size', 2), run.arg(inst, key, 'motion_vec_scale', 1))
    uv, frame, size, amount = _even(uv, frame, _wide(size, 2), amount)
    a, b, w = (_looped if 'Looping' in key[0] else _frames)(frame, size)
    m = (_wide(_look(run, tex[2], flip_uv(uv, size, a), d).a, 4)[:, :2] - 0.5) * 2 * amount if tex[2] is not None and np.any(amount) else 0.0
    ua, ub = flip_uv(uv - m * w, size, a), flip_uv(uv + m * (1 - w), size, b)
    return {'color%d' % (i + 1): V(d, _look(run, tex[i], ua, d).a * (1 - w) + _look(run, tex[i], ub, d).a * w) for i in (0, 1)}


@lazy('FieldSample')
def _field_sample(run, inst, key, k):
    p = run.raw(inst, key, 'tex')
    tex = run.env.texture(p.get('path'), p.get('srgb', False))
    f = run.arg(inst, key, 'field_uv', 6)
    uv = f.a[:, [0, 3]]
    if tex is None:
        return {'field_' + c: V(UNI, np.array([[0.5, 0.0, 0.0]], run.dtype)) for c in 'rgba'}
    c, gx, gy = run.env.sample_grad(run, tex, uv, f.d)
    out = {}
    for i, name in enumerate('rgba'):
        out['field_' + name] = V(f.d, np.concatenate([c[:, i:i + 1], gx[:, i:i + 1] * f.a[:, 1:3] + gy[:, i:i + 1] * f.a[:, 4:6]], 1))
    return out


# ---------- частицы: группа, случайные числа, часы

@source('NodeIDHash')
def _node_hash(run, node):
    return V(UNI, np.full((1, 1), node['hash'], run.dtype))


@source('GraphIDHash')
def _graph_hash(run, node):
    return V(UNI, np.full((1, 1), node['inst'].hash, run.dtype))


@source('RandomSeed')
def _seed(run, node):
    return run.state.get('@seed') or V(UNI, np.full((1, 1), 0.5, run.dtype))


@lazy('UniqueRandomValue')
def _own_random(run, inst, key, k):
    """Три случайных числа этого узла у каждой частицы."""
    d, (own, s) = run.same(_seed(run, None), run.arg(inst, key, 'seed', 1))
    own, s = _even(own, s)
    return V(d, hash3(np.concatenate([own * 0 + inst.record(key)['hash'], own, s], 1)).astype(run.dtype))


@source('ObjectSeed')
def _object_seed(run, node):
    """Случайное число вещи — одно на все её вершины и точки."""
    return run.uniform(run.env.seed)


@source('AnimationData')
def _animation(run, node):
    """Какая доля анимации прошла: у самого монстра и у того, на ком он висит. Скорости здесь обычные."""
    share = run.uniform(run.env.lines.get(SHARE, 0.0))
    return {'animation_percent': share, 'attached_animation_percent': share, 'animation_speed': run.uniform(1.0), 'attached_animation_speed': run.uniform(1.0)}


@source('GuardSkillData')
def _guard(run, node):
    """Щит умений защиты: у боссов его нет."""
    return {k: run.uniform(0.0) for k in ('current_shield', 'max_shield', 'absorb_percent')}


@source('SyncedRandomSeed')
def _synced(run, node):
    return {'output': run.uniform(run.env.synced[0]), 'attached_output': run.uniform(run.env.synced[1])}


@source('Time')
def _time(run, node):
    return run.uniform(run.env.time)


@source('TimelineFloat DynamicFloat DynamicFloat4 EpkFloat')
def _timeline(run, node):
    """Величина, которой управляет анимация (добавка к телу, сама игра): пока её никто не меняет — значение из графа."""
    return run.uniform(run.env.lines.get(node.get('line'), node.get('dynamic', 0.0)))


@source('DynamicBool')
def _switch(run, node):
    """То же, но «да» или «нет». В файлах 1.0.1 такой узел один — выключатель для отладки (debug_MakeOrphan), в игре он выключен."""
    return V(UNI, np.full((1, 1), bool(run.env.lines.get(node.get('line'), node.get('dynamic', 0.0)))))


@op('SetRandomSeed', 'in_connection seed')
def _set_seed(run, n, c, s):
    run.state['@seed'] = V(PART if len(s) > 1 else UNI, s)
    return {'out_connection': s * 0}


@source('FromVertexVariance')
def _variance(run, node):
    """Своё случайное число каждой частицы прежнего формата; у остальных его нет."""
    v = run.env.variance
    return run.uniform(0.0) if v is None else V(PART, np.asarray(v, run.dtype)[:, None])


def numbers(run):
    """Номера частиц в испускателе (при рисовании в массивах только живые)."""
    n = run.env.numbers
    return (np.arange(run.env.count) if n is None else n)[:, None].astype(run.dtype)


@source('ParticleGroupID')
def _group(run, node):
    i, g = numbers(run), run.env.group
    return {'id': V(PART, np.mod(i, g)), 'group_index': V(PART, np.floor(i / g)), 'group_size': run.uniform(g)}


@source('ParticleIndex')
def _index(run, node):
    i = numbers(run)
    return {'index': V(PART, i), 'index_fraction': V(PART, i / max((run.env.total or run.env.count) - 1, 1))}


@source('HashParticleId')
def _hash_id(run, node):
    i = numbers(run).astype(float)
    return V(PART, hash3(np.concatenate([i, i * 0 + run.env.seed * 91.7 + 0.37, i * 0 + 5.0], 1))[:, :1].astype(run.dtype))


def in_group(run, a, index):
    """Строка a соседа по группе с номером index (по кругу)."""
    n, g = run.env.count, run.env.group
    base = np.arange(n) // g * g
    return _full(a, n)[np.minimum(base + np.mod(_full(index, n)[:, 0].astype(np.int64), g), n - 1)]


def group_shift(run, offset, clamp):
    n, g = run.env.count, run.env.group
    own = np.arange(n) % g
    o = own + _full(offset, n)[:, 0].astype(np.int64)
    return (np.where(_full(_yes(clamp), n)[:, 0], np.clip(o, 0, g - 1), np.mod(o, g)))[:, None].astype(float)


op('BroadcastParticleGroup1Float4AtIndex', 'data:4 index_0')(lambda run, n, a, i: {'output_0': in_group(run, _wide(a, 4), i), '@d': PART})
op('BroadcastParticleGroup1UInt4AtIndex', 'data:4 index_0')(lambda run, n, a, i: {'output_0': in_group(run, _wide(a, 4), i), '@d': PART})
op('BroadcastParticleGroup1Float4AtOffset', 'data:4 clamp_offsets offset_0')(lambda run, n, a, c, o: {'output_0': in_group(run, _wide(a, 4), group_shift(run, o, c)), '@d': PART})


@op('BroadcastParticleGroupFloat4Sum', 'data:4')
def _group_sum(run, n, a):
    c, g = run.env.count, run.env.group
    a = _full(_wide(a, 4), c)
    s = np.add.reduceat(a, np.arange(0, c, g), axis=0)
    return {'output': np.repeat(s, g, 0)[:c], '@d': PART}


@op('RandomDirectionInCone', 'direction:3 cone_size seed:2')
def _cone(run, n, d, c, s):
    d, c, s = _even(_wide(d, 3), c, _wide(s, 2))
    length = np.linalg.norm(d, axis=1, keepdims=True)
    u = np.where(length > 1e-9, d / np.maximum(length, 1e-12), [[0, 0, -1.0]])
    side = np.where(np.abs(u[:, :1]) > 0.999, [[0, 1.0, 0]], [[1.0, 0, 0]])
    tilt = quat_axis(unit(np.cross(u, side)), np.clip(s[:, 1:2], 0, 1) * np.clip(c, 0, 2 * math.pi))
    turn = quat_axis(u, np.clip(s[:, :1], 0, 1) * 2 * math.pi)
    return quat_rotate(quat_rotate(d, tilt), turn).astype(run.dtype)


@op('ImpulseBoxExplosion', 'box_center:3 box_size:3 box_rot_quat:4 inverse_mass inverse_tensor origin:3 pressure falloff_distance falloff_factor')
def _box_blast(run, n, center, size, rot, im, it, origin, pressure, radius, factor):
    center, size, rot, im, it, origin, pressure, radius, factor = _even(center, _wide(size, 3), rot, im, it, _wide(origin, 3), pressure, radius, factor)
    size = np.abs(size)
    half = size * 0.5
    src = quat_rotate(origin - center, quat_conj(rot))       # взрыв в осях коробки
    vel, ang = np.zeros_like(src), np.zeros_like(src)
    area = np.stack([size[:, 1] * size[:, 2], size[:, 0] * size[:, 2], size[:, 0] * size[:, 1]], 1)
    for i in range(3):                                       # три грани, повёрнутые ко взрыву
        nrm = np.zeros_like(src)
        nrm[:, i] = np.sign(src[:, i])
        flat = nrm * (nrm * src).sum(1, keepdims=True) - src  # вдоль грани — в сторону от взрыва
        big = np.abs(flat).argmax(1)
        row = np.arange(len(flat))
        flat = flat * (half[row, big] / np.maximum(np.abs(flat[row, big]), 1e-7))[:, None]
        mid = nrm * half
        gap = mid - src
        push = pressure * area[:, i:i + 1] * (nrm * gap).sum(1, keepdims=True) / np.maximum(np.linalg.norm(gap, axis=1, keepdims=True), 1e-7)
        s = [falloff(np.linalg.norm(q - src, axis=1, keepdims=True), radius, factor) for q in (mid, mid - flat, mid + flat)]
        vel += nrm * im * push * (s[0] + s[1] + s[2]) / 3.0
        ang += np.cross(flat, nrm) * it * push * (s[0] - s[1]) + np.cross(nrm, flat) * it * push * (s[0] - s[2])
    return {'velocity': quat_rotate(vel, rot), 'angular_velocity': quat_rotate(ang, rot)}


@op('FirstFaceOnBox', 'direction:3 box_center:3 box_size:3 box_rot_quat:4')
def _box_face(run, n, d, center, size, rot):
    """Четыре угла грани коробки, которая смотрит вдоль direction."""
    d, center, size, rot = _even(_wide(d, 3), center, _wide(size, 3), rot)
    half = np.abs(size) * 0.5
    local = quat_rotate(d, quat_conj(rot))
    ax = np.abs(local).argmax(1)
    row = np.arange(len(ax))
    out = {}
    for j, (su, sv) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1))):
        p = np.zeros_like(half)
        p[row, ax] = np.where(local[row, ax] < 0, -1.0, 1.0) * half[row, ax]
        p[row, (ax + 1) % 3] = su * half[row, (ax + 1) % 3]
        p[row, (ax + 2) % 3] = sv * half[row, (ax + 2) % 3]
        out['p%d' % j] = quat_rotate(p, rot) + center
    return out


@op('ClosestPointOnBox', 'in_point:3 box_center:3 box_size:3 box_rot_quat:4')
def _box_near(run, n, p, center, size, rot):
    """Точка на поверхности коробки, ближайшая к данной, нормаль её грани и внутри ли коробки сама данная точка."""
    p, center, size, rot = _even(_wide(p, 3), center, _wide(size, 3), rot)
    half = np.abs(size) * 0.5
    local = quat_rotate(p - center, quat_conj(rot))
    inside = (np.abs(local) + 1e-3 < half).all(1, keepdims=True)
    held = np.clip(local, -half, half)
    side = np.where(held < 0, -1.0, 1.0)
    faces = np.repeat(held[:, None], 3, 1)                  # три грани, что смотрят в сторону точки
    faces[:, range(3), range(3)] = side * half
    far = ((faces - local[:, None]) ** 2).sum(2)
    row = np.arange(len(p))
    ax = np.where((far[:, 2] < far[:, 1]) & (far[:, 2] < far[:, 0]), 2, np.where(far[:, 1] < far[:, 0], 1, 0))
    nrm = np.zeros_like(held)
    nrm[row, ax] = side[row, ax]
    return {'output': quat_rotate(faces[row, ax], rot) + center, 'normal': quat_rotate(nrm, rot), 'inside_box': inside}


@op('ComputePointImpulse', 'center_of_mass:3 hit_point:3 impulse:3 inverse_mass')
def _point_blow(run, n, center, hit, impulse, im):
    """Толчок в точку тела: к середине тела — скорость, поперёк — вращение; в самую середину — одна скорость."""
    center, hit, impulse, im = _even(_wide(center, 3), _wide(hit, 3), _wide(impulse, 3), im)
    arm = center - hit
    dist = np.linalg.norm(arm, axis=1, keepdims=True)
    arm = arm / np.maximum(dist, 1e-3)
    push = impulse * im * 1e4
    along = (arm * push).sum(1, keepdims=True)
    mid = dist < 1e-3
    return {'velocity': np.where(mid, push, np.maximum(along, 0.0) * arm),
            'angular_velocity': np.where(mid, 0.0, np.cross(push - along * arm, arm) / np.maximum(dist, 1e-3))}


@lazy('FadeByTime')
def _fade_by_time(run, inst, key, k):
    """Прежний узел проявления: непрозрачность набирается за fadein секунд, держится active и сходит за fadeout (0 — не сходит).
    Счёт — от начала самого объекта."""
    active, out, begin, cut = [float(x) for x in ((inst.param(key)[0].get('value') or []) + [0.0] * 4)[:4]]
    v = run.arg(inst, key, 'in_albedo', 4)
    t = max(float(run.env.t1), 0.0)
    a = _wide(v.a, 4).copy()
    shown = min(t / begin, 1.0) if begin > 0 else 1.0
    a[:, 3] = a[:, 3] - 0.49 + shown * cut if str(getattr(run.env, 'mode', '')).startswith('AlphaTest') else a[:, 3] * shown
    if out > 0:
        a[:, 3] -= min(max((t - active - begin) / out, 0.0), 1.0)
    return {'out_albedo': V(v.d, a)}


# ---------- земля: ровный пол z = 0

op('TerrainHeightMap', 'world_pos:3')(lambda run, n, p: {'projected_world_pos': np.concatenate([_wide(p, 3)[:, :2], _wide(p, 3)[:, :1] * 0 - getattr(run.env, 'above', 0.0)], 1)})
source('TerrainHeightUpDir')(lambda run, node: {'up_dir': run.uniform([0.0, 0.0, -1.0])})
source('TerrainHeightMapNormal')(lambda run, node: {'world_normal': run.uniform([0.0, 0.0, -1.0])})
source('TileGroundVelocity')(lambda run, node: {'velocity': run.uniform([0.0, 0.0, 0.0]), 'height_threshold': run.uniform(0.0)})
source('SceneColliders')(lambda run, node: {'walkability': run.uniform(1e4), 'projectile': run.uniform(1e4)})      # до ближайшей стены: пол съёмки пуст
source('SceneColliderCollisionPlane')(lambda run, node: {'plane': run.uniform([0.0, 0.0, 1.0, 0.0]), 'collision': run.uniform(0.0), 'valid': run.uniform(0.0)})
source('SubSceneToWorld')(lambda run, node: {'transform': run.uniform([1.0, 0, 0, 0, 1.0, 0, 0, 0, 1.0])})
op('SampleGlobalWind', 'world_pos:3 decay_height')(lambda run, n, p, h: {'wind': _wide(p, 3) * 0})        # ветра на полу съёмки нет
source('GetGroundTBN')(lambda run, node: {'tbn_basis': run.uniform([1.0, 0, 0, 0, -1.0, 0, 0, 0, -1.0])})
op('TileGroundUVs', 'world_pos:3')(lambda run, n, p: {'uv': _wide(p, 3)[:, :2] * run.dtype(1 / 250.0)})


@lazy('SampleTileGroundNormalTexture')
def _ground_relief(run, inst, key, k):
    """Рельеф земли места, где стоит босс: по нему рвутся края волн и пыли, стелющихся по полу."""
    uv = run.arg(inst, key, 'uv', 2)
    v = _look(run, run.env.texture(run.lib.relief, False), uv.a, uv.d)
    return {'normal': V(v.d, v.a[:, :2]), 'ambient_occlusion': V(v.d, v.a[:, 2:3]), 'glossiness': V(v.d, v.a[:, 3:4])}


source('SampleTileGroundNormalTextureTriplanarTbn')(lambda run, node: {'tbn_normal': run.uniform([0.0, 0.0, 1.0]), 'ao': run.uniform(1.0), 'gloss': run.uniform(0.25)})
source('SampleTileGroundTextureTriplanar')(lambda run, node: {'rgba': run.uniform(tuple(run.lib.stone) + (1.0,)), 'spec_color': run.uniform([0.04] * 3), 'metallic': run.uniform(0.0)})


@source('SampleTileGroundTexture')
def _ground_colour(run, node):
    """Цвет земли под слоем: ровная грязь или, если рисовальщик его знает (env.soil), сам пол под точкой — тогда и блик у него уже свой."""
    soil = getattr(run.env, 'soil', None)
    if soil is None:
        return {'rgba': run.uniform(tuple(run.lib.ground) + (1.0,)), 'spec_color': run.uniform([0.04] * 3), 'metallic': run.uniform(0.0)}
    own = soil.astype(run.dtype)
    return {'rgba': V(PIX, np.concatenate([own, np.ones((len(own), 1), run.dtype)], 1)), 'spec_color': run.uniform([0.0] * 3), 'metallic': run.uniform(0.0)}


source('DustColor')(lambda run, node: {'color': run.uniform(tuple(run.lib.dust) + (1.0,))})


@lazy('Transform4')
def _transform4(run, inst, key, k):
    """Точка (w = 1) или направление (w = 0) из осей модели; матрица — строками, сдвиг последней."""
    p, m = run.arg(inst, key, 'input', 4), run.arg(inst, key, 'inmatrix', None)
    if m.a.shape[1] != 16:
        return p
    d, (a, b) = run.same(p, m)
    a = _wide(a, 4)
    return V(d, sum(a[:, i:i + 1] * b[:, 4 * i:4 * i + 4] for i in range(4)))


# ---------- камера

source('CameraPos')(lambda run, node: {'cam_pos': run.uniform(run.env.camera.pos)})
source('CameraForwardDirection')(lambda run, node: {'dir': run.uniform(run.env.camera.forward)})
source('CameraRightDirection')(lambda run, node: {'dir': run.uniform(-run.env.camera.right)})      # оси игры левые: см. MIRROR в boss_clips.py
source('CameraUpDirection')(lambda run, node: {'dir': run.uniform(run.env.camera.up)})
source('ModelOrigin')(lambda run, node: {'model_origin': run.uniform(run.env.origin), 'scale': run.uniform(run.env.scale)})
def _turned(run):
    """Поворот предмета: строки — его оси в мире. Кто стоит прямо (частицы, само тело), поворота не называет; связки с recipe 1 сняты без него."""
    rows = getattr(run.env, 'rows', None) if run.lib.recipe > 1 else None
    return np.eye(3) if rows is None else np.asarray(rows, float)


def _sized(run):
    """Во сколько раз предмет больше своей сетки по каждой своей оси: его размер, а у луча ещё и растяжка до цели."""
    grow = getattr(run.env, 'grow', None)
    return run.env.scale * (np.ones(3) if grow is None else np.asarray(grow, float))


source('ObjectTransform')(lambda run, node: run.uniform([x for row in _turned(run) * _sized(run)[:, None] for x in (*row, 0.0)] + [*run.env.origin, 1.0]))
source('SceneCollidersLineOfSight')(lambda run, node: run.uniform(1.0))      # на полу съёмки стен нет: частицу от испускателя ничто не заслоняет
source('AttachedBindTransform')(lambda run, node: run.uniform(np.eye(4).ravel()))      # точки тела и так в его осях, в позе сборки
source('StartTime')(lambda run, node: run.uniform(run.env.time - run.env.t1))
source('ModelTransformDecompose')(lambda run, node: {'rotation': run.uniform(_turned(run).ravel()), 'scale': run.uniform(_sized(run) if run.lib.recipe > 1 else [1.0] * 3),
                                                              'translation': run.uniform(run.env.origin)})
op('ViewDir', 'world_pos:3')(lambda run, n, p: {'world_view_dir': unit(p - np.array([run.env.camera.pos], run.dtype))})
op('Project', 'world_pos:3')(lambda run, n, p: {'projected_pos': run.env.camera.project(p)})
op('FresnelFactor', 'world_pos:3 world_normal:3')(lambda run, n, p, m: {'fresnel_factor': (lambda c: np.clip(number(n, 0) + (1 - number(n, 0)) * np.power(np.clip(1 - c, 0, 1), 5), 1e-5, 1 - 1e-5))(
    (unit(np.array([run.env.camera.pos], run.dtype) - p) * m).sum(1, keepdims=True))})          # нормаль — как дана: у смешанной из двух длина меньше единицы
op('DepthDistance', 'world_pos:3')(lambda run, n, p: {'distance': run.env.depth_gap(run, _wide(p, 3))})
op('DepthProjection', 'world_pos:3')(lambda run, n, p: {'projected_pos': run.env.depth_point(run, _wide(p, 3))})


@op('CombineWorldNormals', 'world_normal0:3 world_normal1:3 weight0 weight1 tbn_basis:9')
def _world_normals(run, n, a, b, wa, wb, m):
    a, b, wa, wb, m = _even(_wide(a, 3), _wide(b, 3), wa, wb, m)
    back = m.reshape(-1, 3, 3).transpose(0, 2, 1).reshape(-1, 9)

    def slope(v):
        t = by_matrix(v, back)
        return -t[:, :2] / np.where(np.abs(t[:, 2:]) > 1e-7, t[:, 2:], 1e-7)
    g = slope(a) * wa + slope(b) * wb
    return {'res_world_normal': by_matrix(unit(np.concatenate([-g, g[:, :1] * 0 + 1], 1)), m)}


@op('HeightmapProject', 'in_pos:4')
def _on_the_ground(run, n, p):
    """Сетка, уложенная на рельеф земли и поднятая над ней: пол съёмки ровный, остаётся только подъём."""
    return {'out_pos': p - np.array([[0.0, 0.0, number(n, 0), 0.0][:p.shape[1]]], p.dtype)}


@lazy('ParallaxDecal')
def _sunken(run, inst, key, k):
    """Рисунок с глубиной: взгляд идёт под поверхность, пока не упрётся в рельеф картинки, — видна та её точка, в которую упёрся.
    Глубина рельефа — height_offset и сумма каналов картинки с весами height_mask; меньше нуля — выше поверхности."""
    p = run.raw(inst, key, 'heightmap')
    tex = run.env.texture(p.get('path'), p.get('srgb', False))
    d, (pos, uv, mask, deep, steps, lod) = run.same(*(run.arg(inst, key, name, n) for name, n in (
        ('in_world_pos', 3), ('in_uv', 2), ('height_mask', 4), ('height_offset', 1), ('steps_count', 1), ('mip_level', 1))))
    pos, uv, mask, deep = _even(pos, _wide(uv, 2), _wide(mask, 4), deep)
    if tex is None:
        return {'out_uv': V(d, uv), 'out_world_pos': V(d, pos)}
    along, across = run.env.axes()                           # куда и насколько идут u и v в мире
    ray = unit(pos - np.asarray(run.env.camera.pos, run.dtype))
    down = np.maximum(np.abs((ray * unit(np.cross(along, across))).sum(1, keepdims=True)), 1e-3)
    uu, vv, uw = ((a * b).sum(1, keepdims=True) for a, b in ((along, along), (across, across), (along, across)))
    ru, rv, det = (ray * along).sum(1, keepdims=True), (ray * across).sum(1, keepdims=True), np.maximum(uu * vv - uw * uw, 1e-12)
    move = np.concatenate([ru * vv - rv * uw, rv * uu - ru * uw], 1) / det / down      # сдвиг картинки на единицу глубины
    tall = mask.sum(1, keepdims=True)
    at, step = deep + np.minimum(tall, 0.0), np.abs(tall)
    for _ in range(int(steps.flat[0]) + 1):
        there = at + step
        low = deep + (_look(run, tex, uv + move * there, d, float(lod.flat[0])).a * mask).sum(1, keepdims=True)
        go = there < low
        at, step = np.where(go, there, at), np.where(go, step, step * 0.5)
    return {'out_uv': V(d, (uv + move * at).astype(run.dtype)), 'out_world_pos': V(d, (pos + ray * at / down).astype(run.dtype))}


@op('GetScreenspaceWorldToUvTBN', 'world_pos:3 uv:2')
def _screen_tbn(run, n, p, u):
    """Третья ось — к зрителю: по ней декаль, ушедшую под землю, поднимают на её поверхность; у того, что над землёй, она ничего не меняет."""
    m = np.zeros((len(p), 9), run.dtype)
    m[:, 0], m[:, 4], m[:, 8] = 1, -1, -1
    return {'world_to_uv': m}


# ---------- ленты из цепочки частиц: гладкая кривая через четыре точки

@op('MakeHermiteSpline', 'p0:3 p1:3 p2:3 p3:3 spline_strength')
def _make_spline(run, n, p0, p1, p2, p3, k):
    """Концы среднего куска и касательные в них; касательная — по соседям, с учётом расстояний между точками."""
    p0, p1, p2, p3, k = _even(p0, p1, p2, p3, np.clip(k, 0, 1))
    l0, l1, l2 = (np.linalg.norm(b - a, axis=1, keepdims=True) for a, b in ((p0, p1), (p1, p2), (p2, p3)))
    line = p2 - p1

    def tangent(a, b, la, lb):       # касательная в средней точке, в долях среднего куска
        far = (la > 5e-2) & (lb > 5e-2)
        t = (_div(a, la) * lb + _div(b, lb) * la) / np.maximum(la + lb, 1e-9) * l1
        return np.where(far, t, line)
    m1, m2 = tangent(p1 - p0, line, l0, l1), tangent(line, p3 - p2, l1, l2)
    return {'spline': np.concatenate([p1, line + (m1 - line) * k, p2, line + (m2 - line) * k], 1)}


@op('SampleHermiteSpline', 'spline:12 time')
def _sample_spline(run, n, s, t):
    s, t = _even(s, np.clip(t, 0, 1))
    t2, t3 = t * t, t * t * t
    return s[:, :3] * (2 * t3 - 3 * t2 + 1) + s[:, 3:6] * (t3 - 2 * t2 + t) + s[:, 6:9] * (3 * t2 - 2 * t3) + s[:, 9:] * (t3 - t2)


@op('SampleHermiteSplineDerivative', 'spline:12 time')
def _sample_slope(run, n, s, t):
    s, t = _even(s, np.clip(t, 0, 1))
    t2 = t * t
    return s[:, :3] * (6 * t2 - 6 * t) + s[:, 3:6] * (3 * t2 - 4 * t + 1) + s[:, 6:9] * (6 * t - 6 * t2) + s[:, 9:] * (3 * t2 - 2 * t)


def neighbours(run, i):
    """Память других частиц группы; место у чтения соседей зовётся position, а в самой памяти — pos."""
    out = {k: in_group(run, v, i).astype(run.dtype if v.dtype != bool else bool) for k, v in run.env.stored.items()}
    return dict(out, position=out['pos'], **{'@d': PART}) if 'pos' in out else dict(out, **{'@d': PART})


@op('ReadParticleGroupAtOffset', 'clamp_offsets offset')
def _read_shift(run, n, c, o):
    return neighbours(run, group_shift(run, o, c))


@op('ReadParticleGroupAtIndex', 'index')
def _read_index(run, n, i):
    return neighbours(run, i)


# ---------- связь со светом: только метки, на цвет здесь не влияют

for _t in ('EnableNonOrthonormalTBN', 'HDR', 'DisableGINormalOutput', 'ForceAccurateLighting', 'UseBentNormalContactShadows'):
    source(_t)(lambda run, node: {'connection': run.uniform(0.0)})
for _t in ('OutputBentNormal', 'OutputBentNormalShadowSharpness', 'MultiplyIndirectLight3', 'OutCustomDepth', 'WriteScreenspaceShadows',
           'AlphaTest', 'DisableEarlyZOpt', 'TBNScaledTransform', 'WriteSubsurfacePos'):
    source(_t)(lambda run, node: {'connection': run.uniform(0.0)})
source('ReadBayerNoise')(lambda run, node: {'bayer_noise': run.uniform(0.5)})       # сетка точек экрана: нужна только теням


# ---------- граф, материал и проход

def split_kind(t):
    m = re.fullmatch(r'(.*?[A-Za-z])([234])', t)
    return (m[1], int(m[2])) if m else (t, 1)


class Graph:
    """Граф игры: узлы, связи и что он пишет на каждом этапе."""

    def __init__(self, path, j):
        self.path = path
        self.meta = {k: v for k, v in j.items() if k not in ('nodes', 'links', 'unused_links')}
        self.nodes, self.links = {}, {}
        for n in j.get('nodes') or []:
            self.nodes[(n['type'], n.get('index', 0), n.get('stage') or '')] = n
        for l in j.get('links') or []:
            s, d = l['src'], l['dst']
            self.links.setdefault(self.key(d), {}).setdefault(d.get('variable', ''), []).append(
                (d.get('swizzle') or '', self.key(s), s.get('variable', ''), s.get('swizzle') or ''))
        self.reads, self.writes = {}, {}
        for k in self.nodes:
            if k[2] and k[0].startswith('Input'):
                self.reads.setdefault(k[2], []).append(k)
            elif k[2] and k in self.links:
                self.writes.setdefault(k[2], []).append(k)
            elif k[0] == 'OutputVertexFade' and k in self.links:        # что вершины передают точкам: пишется, когда они уже на месте
                self.writes.setdefault('VertexOutput_Final', []).append(k)
        self.free = [k for k in self.nodes if not k[2] and k in self.links and k[0] in ('WriteParticleData', 'RecordCollision')]
        self.loops = {k: self._loop(k, n) for k, n in self.nodes.items() if k[0] == '<Group>' and any(s.get('name') == '<loop_count>' for s in n.get('input_slots') or [])}

    def _loop(self, key, node):
        """Рамка, которую граф проходит несколько раз: (её величины, что меняются от круга к кругу; узлы внутри, вместе с вложенными рамками)."""
        names, inside, more = {'%s_%d' % key[:2]}, set(), True
        while more:
            more = {k for k, n in self.nodes.items() if n.get('group_id') in names and k not in inside}
            inside |= more
            names |= {'%s_%d' % k[:2] for k in more if k[0] == '<Group>'}
        return [s['name'] for s in node['input_slots'] if s.get('loop')], inside

    @staticmethod
    def key(d):
        return d['type'], d.get('index', 0), d.get('stage') or ''


class Inst:
    """Граф в материале: свои значения параметров и память постоянных узлов."""

    def __init__(self, graph, values, order):
        self.graph, self.order = graph, order
        self.values = {c['name']: c['parameters'] for c in values or []}
        self.hash = float(hash3(np.array([[order, 11.0, 0.5]]))[0, 0])
        self.fixed, self._records = {}, {}
        self.dead = False
        self.gain = 1.0                       # какую долю своего света граф добавляет
        self.const = {}

    def param(self, key):
        """Параметры узла: из материала вместо записанных в графе. Пустое значение в материале — это ноль, а не «как в графе»:
        файлы игры не пишут нули, а не изменённых параметров в материале просто нет."""
        node = self.graph.nodes[key]
        base = [dict(p) for p in node.get('parameters') or [{}]]
        own = self.values.get(node.get('custom_parameter'))
        for i, p in enumerate(own or []):
            if i < len(base):
                base[i] = dict(p)
            else:
                base.append(dict(p))
        return base

    def record(self, key):
        """Узел, готовый к счёту: параметры, кривые, свой случайный номер."""
        r = self._records.get(key)
        if r is None:
            ps = self.param(key)
            n = sum(map(ord, key[0])) * 31 + key[1]
            r = {'params': ps, 'inst': self, 'hash': float(hash3(np.array([[self.order * 17.0 + 1, n, 2.5]]))[0, 0])}
            if key[0] in ('Spline5', 'SplineGrayscale', 'SplineColour'):
                p = ps[0]
                r['curves'] = [Curve(p[c]) for c in ('RGBA' if 'R' in p else 'A' if 'A' in p else '')] or [Curve(p)]
            d = self.graph.nodes[key].get('custom_dynamic')
            if d:
                own = isinstance(d[0], dict)                  # {имя, значение по умолчанию} или только имя
                r['line'] = d[0].get('name') if own else d[0]
                v = (d[0].get('default_parameter') or {}).get('value') or 0.0 if own else 0.0
                r['dynamic'] = [float(x) for x in v] if isinstance(v, list) else float(v)
            self._records[key] = r
        return r

    def is_const(self, key, _seen=()):
        """Ответ узла не зависит ни от частицы, ни от времени: хватит посчитать один раз."""
        c = self.const.get(key)
        if c is None:
            t = key[0]
            c = t in STEADY or (not key[2] and key not in self.graph.loops and (t in OPS or split_kind(t)[0] in OPS or t in LAZY or t == '<Group>') and t not in NEVER)
            if c and t not in STEADY:
                c = key not in _seen and all(self.is_const(s, _seen + (key,)) for ls in (self.graph.links.get(key) or {}).values() for _w, s, _v, _z in ls)
            self.const[key] = c
        return c


STEADY = {'ConstantFloat', 'ConstantPixel', 'ConstantVertex', 'ConstantInt', 'ConstantUInt', 'ConstantFloat2', 'ConstantPixel2', 'ConstantVertex2',
          'ConstantFloat3', 'ConstantPixel3', 'ConstantVertex3', 'ConstantFloat4', 'ConstantPixel4', 'ConstantVertex4', 'ConstantBool', 'ConstantPixelBool', 'Zero', 'ZeroUInt', 'One', 'OneUInt', 'Two',
          'TwoUInt', 'Half', 'Pi', 'Tau', 'Epsilon', 'True', 'False', 'IsTool', 'NodeIDHash', 'GraphIDHash', 'TerrainHeightUpDir',
          'TerrainHeightMapNormal', 'Spline5', 'SplineGrayscale', 'SplineColour'}
NEVER = {'FadeByTime', 'SetRandomSeed', 'RecordCollision', 'WriteParticleData', 'ReadParticleGroupAtOffset', 'ReadParticleGroupAtIndex', 'SampleTexture',
         'UniqueRandomValue', 'SampleMotionVecFlipbookLooping2', 'ParallaxDecal', 'SampleTextureAtlas2', 'SampleInputTexture', 'SampleInputTextureLod', 'SampleTextureLod', 'MuddleTex', 'FieldSample', 'SampleFlipbookOnce2', 'SampleMotionVecFlipbookOnce2',
         'DepthDistance', 'DepthProjection', 'Project', 'ViewDir', 'FresnelFactor', 'Transform4', 'BroadcastParticleGroup1Float4AtIndex',
         'BroadcastParticleGroup1UInt4AtIndex', 'BroadcastParticleGroup1Float4AtOffset', 'BroadcastParticleGroupFloat4Sum'}


RELIEF = 'Art/Textures/Environment/Woods/GroundMaterials/G_MDB_Mud01_normal_BC7.dds'      # рельеф земли, если правило связки не называет свой
DUST = 0.078                                    # яркость поднятой с земли пыли: в свете съёмки примерно вдвое светлее её пола, как в записях боёв;
                                                # у зоны берётся только оттенок — пол съёмки у всех боссов один
STONE = 0.024                                   # яркость комьев и плит: на записи верх плиты почти как земля рядом (0,8–1,4), грани камней на
                                                # свету втрое светлее её; здесь — между ними, примерно вдвое светлее пола
SOIL = 0.133                                    # яркость самой земли под огнями босса: средняя у той же грязи, чей рельеф RELIEF


def _as_is(part):
    """Снять со всех картинок материала (part — его запись или её часть) пометку sRGB."""
    for p in part.values() if isinstance(part, dict) else part:
        if isinstance(p, dict) and p.get('srgb') and str(p.get('path', '')).lower().endswith('.dds'):
            p['srgb'] = False
        elif isinstance(p, (dict, list)):
            _as_is(p)


class Library:
    """Материалы и графы из файлов игры (files — с методом text(путь))."""

    ENGINE = 'Metadata/EngineGraphs/GpuParticles/'

    def __init__(self, files):
        self.files = files
        self.graphs = {}
        self.skipped = {}                     # (граф, чего не хватило) → сколько раз пропущен
        self.gain = {}                        # (материал, граф или пусто) → доля его свечения (effects.glow правила)
        self.shade = {}                       # материал → доля света съёмки, которая ему достаётся (effects.shade правила)
        self.matt = {}                        # материал → доля блика, которая ему достаётся (gloss записей effects.shade)
        self.bright = {}                      # материал → во сколько раз он на записи боя ярче (effects.bright правила)
        self.raw = frozenset()                # материалы, чьи картинки берутся как есть, без пересчёта из sRGB (effects.raw правила)
        self.dim = {}                         # материал тела → (доля света съёмки, пока он светит сам, и что ведёт его свечение) (effects.dim правила)
        self.veil = {}                        # материал → дымка, которой он на записи боя затянут (effects.veil правила)
        self.away = {}                        # материал → сколько единиц от начала карты до арены (effects.away правила)
        self.over = None                      # во сколько раз ярче своё сияние того, что лежит на полу (effects.floor правила); None — OVER
        self.recipe = 1                       # как рисуется связка (recipe правила, boss_fx.RECIPES)
        self.above = 0.0                      # на сколько над полом съёмки ложится то, что игра кладёт на землю (TerrainHeightMap)
        self.ground = (0.0125, 0.0135, 0.0165)     # пол съёмки (под трещинами и следами на нём)
        self.relief = RELIEF
        self.zone()

    def zone(self, dust=(0.5, 0.5, 0.5), times=1.0):
        """Пыль, камень и земля места, где стоит босс: оттенок — из настроек зоны (dust_color), яркость — DUST, STONE и SOIL. times —
        во сколько раз пыль этого места ярче обычной против своей земли (effects.dust правила)."""
        mean = max(sum(dust) / 3.0, 1e-3)
        self.dust, self.stone, self.soil = (tuple(k * x / mean for x in dust) for k in (DUST * times, STONE, SOIL))

    def graph(self, path):
        g = self.graphs.get(path)
        if g is None:
            text = self.files.text(path)
            g = self.graphs[path] = Graph(path, json.loads(text[text.index('{'):]))
        return g

    def material(self, path, start=100):
        text = self.files.text(path)
        j = json.loads(text[text.index('{'):])
        if path in self.raw:
            _as_is(j)
        return [Inst(self.graph(g['parent']), g.get('custom_parameters'), start + i) for i, g in enumerate(j.get('graphinstances') or [])]

    def engine(self, *names):
        """Основные графы движка: рождение, жизнь, движение, поворот к камере."""
        return [Inst(self.graph(self.ENGINE + n + '.fxgraph'), None, i) for i, n in enumerate(names)]

    def skip(self, inst, why):
        inst.dead = True
        k = (inst.graph.path, why)
        self.skipped[k] = self.skipped.get(k, 0) + 1


class Run:
    """Счёт графов: state — величины частиц, вершин или точек; env — кадр, камера, текстуры, испускатель."""

    def __init__(self, lib, insts, state, env, dtype=np.float64):
        self.lib, self.insts, self.state, self.env, self.dtype = lib, insts, state, env, dtype
        self.phase = PART                     # до какой области поднимать вершины: точки кадра — после растеризации
        self.memo = {}
        self.held = {}                        # прочитанное на своём этапе
        self.field = {}                       # точка, в которой сейчас считают высоту (FieldGroup)

    def uniform(self, v):
        return V(UNI, np.atleast_1d(np.asarray(v, self.dtype)).reshape(1, -1))

    def clear(self):
        """Новый шаг: прочитанное и посчитанное забыть."""
        self.memo, self.held = {}, {}

    # ----- области

    def lift(self, v, d):
        """Массив значения v в области d."""
        if v.d == d or v.d == UNI:
            return v.a
        if v.d == PART:
            return v.a if len(v.a) == 1 else v.a[self.env.part_of[d]]
        return self.env.interpolate(v.a)

    def same(self, *vs):
        """Общая область значений и их массивы в ней."""
        d = max(v.d for v in vs)
        if d == VERT and self.phase == PIX:
            d = PIX
        return d, [self.lift(v, d) for v in vs]

    def to_pixels(self, r):
        """Величину по вершинам — в точки кадра."""
        if isinstance(r, V):
            return V(PIX, self.env.interpolate(r.a)) if r.d == VERT else r
        return {k: self.to_pixels(v) for k, v in r.items()} if isinstance(r, dict) and any(isinstance(v, V) for v in r.values()) else r

    def pixels(self):
        """От вершин — к точкам кадра."""
        self.phase, self.dtype = PIX, np.float32
        flat = lambda r: all(v.d != VERT for v in (r.values() if isinstance(r, dict) else [r]) if isinstance(v, V))
        self.memo = {k: r for k, r in self.memo.items() if flat(r)}

    # ----- узлы

    def value(self, inst, key, var, sw=''):
        """Величина на связи: выход var узла key, составляющие sw."""
        if key[0] == '<Group>' or (key[0] == 'FieldGroup' and var[:4] != 'out_') or (key[0] == 'VertexDeform' and var[:9] != 'deformed_'):
            here = self.field.get((inst.order, key))
            if here is None and key in inst.graph.loops and var in inst.graph.loops[key][0]:
                here = self.loop(inst, key)
            if here is not None and var in here:
                v = here[var]
            else:
                links = inst.graph.links.get(key, {}).get(var)
                if not links:
                    return self.uniform(0.0)
                v = self.gather(inst, links, None)
        else:
            r = self.node(inst, key)
            if isinstance(r, dict):
                if var not in r:
                    if len(r) == 1:
                        r = next(iter(r.values()))
                    else:
                        raise NoNode('%s.%s' % (key[0], var))
                else:
                    r = r[var]
            v = r
        if sw and isinstance(v, V):
            k = v.a.shape[1]
            if k == 1:
                return v
            idx = [AXES.index(c) for c in sw]
            if max(idx) >= k:
                return V(v.d, np.concatenate([v.a[:, i:i + 1] if i < k else np.zeros((len(v.a), 1), v.a.dtype) for i in idx], 1))
            return V(v.d, v.a[:, idx[0]:idx[0] + 1] if len(idx) == 1 else v.a[:, idx])
        return v

    def loop(self, inst, key):
        """Рамка с повторами: каждый круг считает её величины заново по прошлым, все разом."""
        mk = (inst.order, key)
        now = self.memo.get(mk)
        if now is not None:
            return now
        (names, inside), links = inst.graph.loops[key], inst.graph.links.get(key, {})
        first = {n: [l for l in links.get(n, []) if l[1] not in inside] for n in names}
        again = {n: [l for l in links.get(n, []) if l[1] in inside] for n in names}
        times = int(self.arg(inst, key, '<loop_count>', 1).a.max())
        now = {n: self.gather(inst, first[n], None) if first[n] else self.uniform(0.0) for n in names}
        try:
            for i in range(times):
                self.field[mk] = {**now, '<loop_index>': self.uniform(i)}
                self.memo = {k: v for k, v in self.memo.items() if k[0] != inst.order or k[1] not in inside}
                now = {n: self.gather(inst, again[n], None) if again[n] else now[n] for n in names}
        finally:
            self.field.pop(mk, None)
            self.memo = {k: v for k, v in self.memo.items() if k[0] != inst.order or k[1] not in inside}
        self.memo[mk] = now
        return now

    def gather(self, inst, links, k, base=None):
        """Вход узла: одна связь целиком или вектор, собранный по составляющим."""
        if len(links) == 1 and not links[0][0]:
            v = self.value(inst, *links[0][1:])
            return V(v.d, v.a[:, :k]) if k and isinstance(v, V) and v.a.shape[1] > k else v
        k = k or 1
        parts = [(w or AXES[:k], self.value(inst, *l)) for w, *l in links]
        k = max([k] + [AXES.index(c) + 1 for w, _v in parts for c in w])
        d, arrays = self.same(*([v for _w, v in parts] + ([base] if base is not None else [])))
        n = max(len(a) for a in arrays)
        kind = bool if all(a.dtype == bool for a in arrays) else self.dtype
        out = np.zeros((n, k), kind)
        if base is not None:
            out[:] = _wide(arrays[-1], k)
        for (w, _v), a in zip(parts, arrays):
            for j, c in enumerate(w):
                out[:, AXES.index(c)] = a[:, min(j, a.shape[1] - 1)]
        return V(d, out)

    def arg(self, inst, key, name, k):
        links = (inst.graph.links.get(key) or {}).get(name)
        if not links:
            return self.uniform(0.0)
        return self.gather(inst, links, k)

    def raw(self, inst, key, name):
        links = (inst.graph.links.get(key) or {}).get(name)
        if not links:
            raise NoNode('%s без входа %s' % (key[0], name))
        return self.value(inst, *links[0][1:])

    def node(self, inst, key):
        fixed = inst.fixed.get(key)
        if fixed is not None:
            return fixed
        mk = (inst.order, key)
        r = self.memo.get(mk)
        if r is not None:
            return r
        t = key[0]
        if SINCE.get(t, 1) > self.lib.recipe:
            raise NoNode(t)
        if key[2] and t.startswith('Input'):
            r = self.held.get(mk)
            if r is None:
                r = self.read(t[5:])
        elif t in SOURCES:
            r = SOURCES[t](self, inst.record(key))
        elif t in self.env.nodes:
            r = self.env.nodes[t](self, inst, key)
        else:
            base, k = split_kind(t)
            if t in LAZY:
                r = LAZY[t](self, inst, key, k)
            else:
                entry, own = OPS.get(t), True
                if entry is None:
                    entry, own = OPS.get(base), False
                if entry is None:
                    raise NoNode(t)
                spec, f = entry
                args = [self.arg(inst, key, name, (1 if own else k) if size == 'N' else int(size)) for name, size in spec]
                d, arrays = self.same(*args) if args else (UNI, [])
                out = f(self, inst.record(key), *arrays)
                if isinstance(out, dict):
                    d = out.pop('@d', d)
                    r = {a: V(d if len(b) > 1 or d != PART else UNI, b) for a, b in out.items()}
                else:
                    r = V(d, out)
        if self.phase == PIX:
            r = self.to_pixels(r)
        if inst.is_const(key):
            inst.fixed[key] = r
        else:
            self.memo[mk] = r
        return r

    def read(self, name):
        v = self.state.get(name)
        if v is None:
            v = self.env.default(self, name)
        return v

    # ----- этапы

    def stage(self, name):
        for inst in self.insts:
            if inst.dead:
                continue
            g = inst.graph
            for k in g.reads.get(name, ()):
                self.held[(inst.order, k)] = self.read(k[0][5:])
            outs = g.writes.get(name)
            if not outs:
                continue
            try:
                new = []
                for k in outs:
                    for var, links in g.links[k].items():
                        old = self.read(k[0]) if any(w for w, *_l in links) else None
                        if old is not None and {c for w, *_l in links for c in w} >= set(AXES[:old.a.shape[1]]):
                            old = None
                        new.append((k[0], self.gather(inst, links, 9 if k[0].endswith('Basis') else 4, old)))
            except NoNode as e:
                self.lib.skip(inst, str(e))
                continue
            for var, v in new:
                if var == 'EmissiveColor' and inst.gain != 1.0:            # граф добавляет к свету только свою долю
                    d, (was, v) = self.same(self.read(var), v)
                    v = V(d, was + (v - was) * self.dtype(inst.gain))
                self.state[var] = v

    def stages(self, names):
        used = {s for i in self.insts if not i.dead for s in (*i.graph.reads, *i.graph.writes)}
        for s in names:
            if s in used:
                self.stage(s)
