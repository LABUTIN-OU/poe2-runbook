# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Точечный свет в петле: где он висит, какого цвета и как освещает тело, пол и частицы.

Источники — из файлов игры: блок Lights объекта (.ao) с состояниями и их переключением по анимациям (у червей лампа на
голове красная, а на время ударов слизью — зелёная) и свет внутри файла анимации эффекта (.ast) с цветом и радиусом по
кадрам. Правило затухания — как у самой игры, записано своими словами: см. reach()."""
import math
import re
import struct

import numpy as np

ACROSS = math.sqrt(0.02)                        # середина источника — такая доля его радиуса
PEAK = 10.0                                     # сила в самой середине, она же потолок


def reach(d, rgb, radius):
    """Во сколько раз цвет источника rgb радиуса radius светит на расстоянии d. К краю сходит в ноль; край тем дальше радиуса,
    чем ярче источник."""
    edge = radius * math.sqrt(2.0 * float(np.abs(rgb).sum()))
    if edge <= 0:
        return np.zeros_like(d)
    fall = np.clip(1.0 - np.minimum(d / edge, 1.0) ** 4, 0.0, 1.0) ** 2
    return np.minimum(PEAK, PEAK * fall / (d / (radius * ACROSS) + 1.0) ** 2)


def shine(lamps, p, n, back=0.0, front=1.0):
    """Свет источников [(место, цвет, радиус)] в точках p с нормалями n: сколько падает, n×3. back — доля, которая видна
    и с обратной стороны (просвечивает): число или своё у каждой точки и цвета (n×1, n×3); front — SubsurfaceFrontScattering."""
    out = np.zeros((len(p), 3), np.float32)
    own = np.ndim(back) > 0                         # просвечивание самого слоя, как у света съёмки (recipe 5)
    for at, rgb, radius in lamps:
        to = np.asarray(at, np.float32) - p
        dot = lambda a, b: a[:, 0] * b[:, 0] + a[:, 1] * b[:, 1] + a[:, 2] * b[:, 2]
        d = np.maximum(np.sqrt(dot(to, to)), 1e-3)
        side = dot(to, n) / d
        if own:
            turned = side[:, None]
            side = np.clip((turned + back) / (1.0 + back), 0.0, 1.0) * (np.clip(1.0 - turned, 0.0, 1.0) * (1.0 - front) + front)
            out += (reach(d, rgb, radius)[:, None] * side).astype(np.float32) * np.asarray(rgb, np.float32)
            continue
        side = np.maximum(side, 0.0) if not back else np.clip((side + back) / (1.0 + back), 0.0, 1.0)
        out += (reach(d, rgb, radius) * side).astype(np.float32)[:, None] * np.asarray(rgb, np.float32)
    return out


# ---------- источники объекта (.ao)

def lights_in(text):
    """Блоки Lights: [{bone, states: {имя: {colour, position, radius}}, usual — состояние, с которого он начинает}]."""
    out = []
    for m in re.finditer(r'\bLights\s*\{([^{}]*)\}', text):
        light = state = None
        for key, value in re.findall(r'(\w+)\s*=\s*("[^"]*"|\S+)', m.group(1)):
            value = value.strip('"')
            if key == 'light':
                light, state = {'kind': value, 'bone': None, 'states': {}, 'usual': None}, None
                out.append(light)
            elif light is None:
                continue
            elif key == 'bone_name':
                light['bone'] = value
            elif key == 'state':
                state = light['states'].setdefault(value, {'colour': (0.0, 0.0, 0.0), 'position': (0.0, 0.0, 0.0), 'radius': 0.0})
                light['usual'] = value if light['usual'] is None else light['usual']
            elif state is not None and key in ('colour', 'position'):
                state[key] = tuple(float(x) for x in value.split())
            elif state is not None and key == 'radius':
                state[key] = float(value)
            elif state is not None and key == 'default_state' and value == 'true':
                light['usual'] = next(k for k, v in light['states'].items() if v is state)
    return [l for l in out if l['states']]


def attached_in(text):
    """Объекты, прикреплённые к телу: [(кость, файл .ao)]."""
    return [(m.group(1), m.group(2)) for m in re.finditer(r'attached_object\s*=\s*"(\S+)\s+([^"\s]+\.ao)[^"]*"', text)]


def turns_in(text):
    """Переключения света по анимациям: [(анимация, в конце ли её, файл лампы | None, состояние, за сколько секунд)]."""
    out = []
    for m in re.finditer(r'\bon_(end_)?(\w+)\s*=\s*\{(.*?)\}', text, re.S):
        lamp = re.search(r"GetAttachedAOByType\(\s*'([^']+)'", m.group(3))
        for state, sec in re.findall(r'SetLightState\(\s*(\w*)\s*,\s*([\d.]+)\s*\)', m.group(3)):
            out.append((m.group(2), bool(m.group(1)), lamp.group(1) if lamp else None, state, float(sec)))
    return out


class Lamp:
    """Источник на теле босса: состояния и когда они меняются (часы петли). place(t) — матрица кости и сдвиг тела. line — доля
    силы по часам петли, ломаная [[секунда, доля], …]: источник, который горит не весь круг."""

    def __init__(self, light, place, usual, turns=(), length=None, line=None):
        self.states, self.place, self.line = light['states'], place, line
        self.usual, self.turns, self.length = self._of(usual), [], length
        for t, state, sec in sorted(turns):
            self.turns.append((t, self._now(t), self._of(state), max(sec, 1e-3)))
        self.back = 0.0
        if length and self.turns and not np.allclose(self._now(length), self.usual):
            self.back = 0.5                                # к концу петли свет возвращается: следующий круг начнётся с него же

    def _of(self, state):
        s = self.states[state]
        return np.array([*s['colour'], *s['position'], s['radius']], float)

    def _now(self, t):
        v = self.usual
        for t0, was, to, sec in self.turns:
            if t >= t0:
                v = was + (to - was) * min((t - t0) / sec, 1.0)
        return v

    def at(self, t):
        """(место, цвет, радиус) или None."""
        v = self._now(t)
        if self.back:
            v = v + (self.usual - v) * min(max((t - self.length) / self.back + 1.0, 0.0), 1.0)
        if self.line:
            v = v * np.append(np.full(3, np.interp(t, *zip(*self.line))), np.ones(4))
        spot = self.place(t)
        if spot is None or v[6] <= 0 or v[:3].max() < 1e-3:
            return None
        W, shift = spot
        return v[3:6] @ W[:3, :3] + W[3, :3] + shift, v[:3], float(v[6])


# ---------- свет внутри анимации эффекта (.ast)

def tracks_light(blob, off, numbers):
    """Дорожка света после дорожек костей: {'colour': ключи (кадр, rgb), 'radius': ключи (кадр, радиус)}."""
    c = struct.unpack_from('<%dI' % numbers, blob, off + 1)
    off += 1 + 4 * numbers + 16 * c[1] + 20 * c[2]
    place = np.frombuffer(blob, '<f4', c[3] * 4, off).reshape(-1, 4)
    off += 16 * c[3]
    colour = np.frombuffer(blob, '<f4', c[4] * 4, off).reshape(-1, 4)
    off += 16 * c[4] + 20 * c[5]                                  # направление — кадр и поворот из четырёх чисел
    size = np.frombuffer(blob, '<f4', c[6] * 4, off).reshape(-1, 4)[:, :2]
    return {'place': place, 'colour': colour, 'radius': size}


def light_of(d):
    """Свет анимации эффекта (.ast версии 7 с одной анимацией): {place, colour, radius — ключи по кадрам, fps, length — с}
    или None. Остальные версии не разобраны — их свет не рисуется."""
    if d[0] != 7 or not d[7] or d[3] != 1:
        return None
    import boss_model
    off = boss_model.ast_bones(d)['end']
    for _ in range(d[7]):
        off += 56 + struct.unpack_from('<H', d, off)[0]
    fps, name = d[off + 2], d[off + 4]
    off += 5 + name
    while not d[off]:
        c = struct.unpack_from('<7I', d, off + 1)
        off += 29 + 16 * (c[1] + c[3] + c[4] + c[6]) + 20 * (c[2] + c[5])
    out = tracks_light(d, off, 7)
    return dict(out, fps=fps, length=float(out['colour'][-1, 0]) / fps)


def lights_of(d, unbundle):
    """Свет анимаций эффекта (.ast версий 10 и новее) — дорожка с пометкой после дорожек костей: {анимация: [{place, colour, radius —
    ключи по кадрам, fps, length — с}]}. unbundle разворачивает сжатый блок файла."""
    if d[0] < 10 or not d[7]:
        return {}
    import boss_model
    _bones, clips, base = boss_model.ast_directory(d, True)
    if not clips:
        return {}
    u, out = unbundle(d[base:]), {}
    for a in clips:
        blob, off = u[a['off']:a['off'] + a['size']], 0
        while off < len(blob):
            c = struct.unpack_from('<8I', blob, off + 1)
            if blob[off] and c[4] and c[6]:
                light, fps = tracks_light(blob, off, 8), float(a['fps'] or 30)
                out.setdefault(a['name'], []).append(dict(light, fps=fps, length=float(max(light[k][-1, 0] for k in ('colour', 'radius'))) / fps))
            off += 33 + 16 * (c[1] + c[3] + c[4] + c[6]) + 20 * (c[2] + c[5])
    return out


class Ember:
    """Свет раскалённого предмета: своего источника у него в файлах нет, а в бою он освещает землю и тела вокруг — игра считает это
    по самому кадру. Цвет и радиус — из правила, по записи боя. spot(t) — где предмет сейчас; горит с start по end и гаснет за FADE."""
    FADE = 0.1

    def __init__(self, spot, rgb, radius, start, end):
        self.spot, self.rgb, self.radius, self.start, self.end = spot, np.asarray(rgb, float), float(radius), start, end

    def at(self, t):
        left = min((self.end + self.FADE - t) / self.FADE, 1.0) if t >= self.start else 0.0
        return (self.spot(min(t, self.end)), self.rgb * left, self.radius) if left > 1e-6 else None


class Halo:
    """Отсвет раскалённого тела: в бою общий свет собирает сияние поверхностей, и волна света по телу освещает его само и землю.
    Сила — ломаная line [(секунда от начала, доля)] по записи боя; место, цвет и радиус — из правила."""

    def __init__(self, spot, rgb, radius, line, start, end):
        self.spot, self.rgb, self.radius, self.line, self.start, self.end = spot, np.asarray(rgb, float), float(radius), np.asarray(line, float), start, end

    def at(self, t):
        k = float(np.interp(t - self.start, self.line[:, 0], self.line[:, 1])) if self.start <= t <= self.end else 0.0
        return (self.spot(t), self.rgb * k, self.radius) if k > 1e-3 else None


class Flare:
    """Свет объекта эффекта: at — точка на полу, где он встал, или функция времени (место, поворот 3×3, размер). Горит с start по end; after —
    с какой секунды своей дорожки, every — через сколько секунд она начинается снова, pace — во сколько раз анимация идёт быстрее."""

    again = True                                       # False — дорожка доходит до every и стоит: движение играется один раз (Thing.laps)

    def __init__(self, light, at, start, end=None, after=0.0, every=None, pace=1.0):
        self.light, self.spot, self.start = light, at if callable(at) else np.asarray(at, float), start
        self.end, self.after, self.every, self.pace = start + light['length'] if end is None else end, after, every, pace

    def at(self, t):
        if not self.start <= t <= self.end:
            return None
        x = (t - self.start) * self.pace
        x = (self.after + ((x % self.every if self.again else self.every) if self.every and x > self.every else x)) * self.light['fps']
        key = lambda rows: np.array([np.interp(x, rows[:, 0], rows[:, i]) for i in range(1, rows.shape[1])])
        rgb, radius = key(self.light['colour']), float(key(self.light['radius'])[0])
        if rgb.max() <= 1e-3 or radius <= 0:
            return None
        if not callable(self.spot):
            return key(self.light['place']) + self.spot, rgb, radius
        at, turn, size = self.spot(t)
        return size * (key(self.light['place']) @ turn) + at, rgb, radius * size
