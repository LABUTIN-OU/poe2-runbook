# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Частицы эффектов игры: рождение, полёт, удары о пол — по графам, которые читает effect_graph.py.

Испускатель (.pet, gpu_emitters) рождает частицы и ведёт их шагами по 1/60 с; их движение описывают графы самой игры
(движок — Metadata/EngineGraphs/GpuParticles, эффект — update_material), здесь — только то, что графы спрашивают у
движка: часы испускателя, место костей, пол, столкновения, память частиц. Оси — игры: z вниз, пол — z = 0."""
import ast
import bisect
import math
import operator
import re

import numpy as np

import effect_graph as G
from effect_graph import NoNode, PART, UNI, V

STEP = 1.0 / 60.0
ACC_PARTS = 16                 # ускорение за шаг — столькими частями, после каждой — удары о пол
SINK = 0.25                    # насколько частица погружена в пол, когда лежит
MAX_CONTACTS = 4
NODES = {}


def node(names):
    def reg(f):
        for n in names.split():
            NODES[n] = f
        return f
    return reg


class Place:
    """Где стоит испускатель: место, поворот, размер и точки его костей (в своих осях). pull — во сколько раз вытянут вдоль себя луч,
    который он рисует: кости уже стоят по вытянутому, а число частиц в файле бывает записано через эту величину. full — размер, до
    которого растёт земля после удара (частиц в ней сразу на весь), shape — какая она: доля угла, доля радиуса, поворот (GroundEffectShape)."""
    __slots__ = ('pos', 'rot', 'scale', 'bones', 'pull', 'full', 'shape')

    def __init__(self, pos=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0, 1.0), scale=(1.0, 1.0, 1.0), bones=None, pull=1.0, full=None, shape=None):
        self.pull, self.full, self.shape = float(pull), full, shape
        self.pos = np.asarray(pos, float)
        self.rot = np.asarray(rot, float)
        self.scale = np.asarray(scale, float)
        self.bones = np.zeros((1, 3)) if bones is None else np.asarray(bones, float).reshape(-1, 3)


class Env:
    """То, что графы спрашивают у движка (общая часть счёта и рисования)."""
    nodes = NODES

    def __init__(self):
        self.count = 1
        self.group = 1
        self.alone = False                 # independent_group_culling: спрятанный кусок не прячет свою группу
        self.seed = 0.5
        self.synced = (0.5, 0.5)
        self.time = 0.0                    # часы игры
        self.stored = {}                   # память частиц
        self.dt = STEP
        self.t0 = self.t1 = 0.0            # часы испускателя: прошлый и этот шаг
        self.duration = 1.0
        self.life = (1.0, 1.0)
        self.burst = 1.0
        self.emitting = self.new = True
        self.pps = None
        self.place = self.was = Place()
        self.contacts = []
        self.origin = (0.0, 0.0, 0.0)
        self.scale = 1.0
        self.lines = {}                    # величины, которые анимация меняет по времени (TimelineFloat)
        self.camera = None
        self.numbers = None                # номера частиц, когда в массивах только живые
        self.variance = None               # случайное число каждой частицы прежнего формата
        self.total = 0
        self.groups = None                 # части сетки: (середины, размеры в сотнях единиц) — для разлетающихся осколков
        self.part_of = {}
        self.locks = locks_of({})          # что частицы берут у испускателя

    def default(self, run, name):
        return run.uniform(0.0)

    def texture(self, path, srgb):
        return None


# ---------- часы и память

@node('ReadParticleEmitterData')
def _data(run, inst, key):
    e, u = run.env, run.uniform
    return {'particle_duration': u(e.life[0]), 'delta_time': u(e.dt), 'particle_delta_time': u(e.dt), 'emitter_time': u(e.t1),
            'prev_emitter_time': u(e.t0), 'emitter_delta_time': u(e.t1 - e.t0), 'emitter_dead_time': u(0.0),
            'emitter_phase': u(max(0.0, e.t1 / e.duration) % (1.0 if e.endless else math.inf)), 'emitter_duration': u(e.duration), 'seed': u(e.seed),
            'emit_burst': u(e.burst), 'bone_count': u(len(e.place.bones)), 'pass_count': u(1.0), 'particle_count': u(e.count),
            'custom_data_a': u([0.0] * 4), 'custom_data_b': u([0.0] * 4), 'normalized_fadeout_time': u(0.0)}


@node('ReadParticleEmitterPhase')
def _phase(run, inst, key):
    e, u = run.env, run.uniform
    return {'emitter_time': u(e.t1), 'prev_emitter_time': u(e.t0), 'emitter_phase': u(max(0.0, e.t1 / e.duration)),
            'prev_emitter_phase': u(max(0.0, e.t0 / e.duration)), 'emitter_duration': u(e.duration), 'is_infinite': u(float(e.endless))}


@node('ReadParticleEmitterNew')
def _new(run, inst, key):
    return {'is_new': run.uniform(1.0 if run.env.new else 0.0), 'is_new_frame': run.uniform(1.0 if run.env.new else 0.0), 'uid': run.uniform(1.0)}


@node('ReadParticleEmitterFlags')
def _flags(run, inst, key):
    u, on = run.uniform, 1.0 if run.env.emitting else 0.0
    return {'reverse_bones': u(1.0 if run.env.reverse else 0.0), 'is_alive': u(on), 'is_interrupted': u(1.0 - on), 'is_visible': u(1.0), 'is_infinite': u(float(run.env.endless)),
            **{k: u(0.0) for k in ('is_teleported', 'is_persistent', 'is_orphaned', 'is_paused', 'is_fadeout', 'dynamic_culling')}}


Env.reverse = False
Env.endless = False                        # испускатель без конца (is_continuous): рожает по кругу, пока его не выключат


@node('ReadParticleData')
def _stored(run, inst, key):
    out = {k: V(PART, a) for k, a in run.env.stored.items()}
    out['out_connection'] = run.uniform(0.0)
    return out


for _name in ('ReadParticleUpdateId', 'DefineGroupSize2', 'DefineGroupSize4', 'DefineGroupSize8', 'DefineGroupSize16', 'DefineGroupSize32', 'DefineGroupSize64', 'DefineGroupSize128', 'SetParticlePixelId', 'FixZPrepassPrecision'):
    NODES[_name] = lambda run, inst, key: {'out_connection': run.uniform(0.0)}
NODES['ReadDynamicCullingPriority'] = lambda run, inst, key: {'culling_priority': run.uniform(0.0)}
NODES['GetSubFrameIndex'] = lambda run, inst, key: {'index': run.uniform(0.0)}
NODES['GetDeltaTime'] = lambda run, inst, key: {'delta': run.uniform(run.env.dt)}
NODES['ParticleRenderPassID'] = NODES['PassID'] = lambda run, inst, key: {'pass_id': run.uniform(0.0)}
# размер тела, на который делятся общие эффекты разных боссов; у эффекта одного босса ссылка выключена
NODES['ActorVisualSizeInformation'] = lambda run, inst, key: {'output': run.uniform([1.0, 1.0, 1.0])}


# ---------- место испускателя

@node('ReadParticleEmitterTransform')
def _transform(run, inst, key):
    a, b, u = run.env.place, run.env.was, run.uniform
    return {'translation': u(a.pos), 'rotation': u(a.rot), 'scale': u(a.scale), 'last_translation': u(b.pos), 'last_rotation': u(b.rot), 'last_scale': u(b.scale)}


@node('ReadParticleEmitterInverseTransform')
def _untransform(run, inst, key):
    """То же место наоборот — для TransformFromDecomposedInverse: точка мира в осях испускателя."""
    a, b, u = run.env.place, run.env.was, run.uniform
    back = lambda p: (u(-np.asarray(p.pos, float)), u(np.asarray(p.rot, float) * [-1.0, -1.0, -1.0, 1.0]), u(1.0 / np.asarray(p.scale, float)))
    return dict(zip(('translation', 'rotation', 'scale', 'last_translation', 'last_rotation', 'last_scale'), back(a) + back(b)))


def bone_at(run, place, index, reverse):
    n = len(place.bones)
    i = np.clip(index[:, 0].astype(np.int64), 0, n - 1)
    if np.any(G._yes(reverse)):
        i = n - 1 - i
    return place.bones[i].astype(run.dtype)


def bone_node(which):
    def f(run, inst, key):
        d, (i, r) = run.same(run.arg(inst, key, 'index', 1), run.arg(inst, key, 'reverse_bones', 1))
        return {'pos': V(d, bone_at(run, getattr(run.env, which), i, r))}
    return f


NODES['GetEmitterBonePosition'] = bone_node('place')
NODES['GetEmitterPrevBonePosition'] = bone_node('was')


def _along(run, share):
    """Путь от первой кости до каждой — у каждой частицы: share — какую долю шага она прожила."""
    way = lambda p: np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(p.bones, axis=0), axis=1))])
    a, b = way(run.env.place), way(run.env.was)
    return a + (b - a) * share


@node('GetEmitterBoneGroupLength')
def _bones_length(run, inst, key):
    share = run.arg(inst, key, 'frame_frac', 1)
    return {'output': V(share.d, _along(run, share.a)[:, -1:].astype(run.dtype))}


@node('FindEmitterBoneIndex')
def _bone_on_the_way(run, inst, key):
    """Между какими костями лежит точка в distance_along от первой; за последней костью — конец последнего отрезка."""
    d, (far, share) = run.same(run.arg(inst, key, 'distance_along', 1), run.arg(inst, key, 'frame_frac', 1))
    far, way = G._even(far, _along(run, share))
    n = way.shape[1]
    if n == 1:
        return {k: run.uniform(v) for k, v in (('index_0', 0.0), ('index_1', 1.0), ('fraction', 0.0))}
    i = np.clip((way <= far).sum(1) - 1, 0, n - 2)
    a, b = (np.take_along_axis(way, k[:, None], 1) for k in (i, i + 1))
    frac = np.clip((far - a) / np.maximum(b - a, 1e-7), 0.0, 1.0)
    return {'index_0': V(d, i[:, None].astype(run.dtype)), 'index_1': V(d, i[:, None].astype(run.dtype) + 1), 'fraction': V(d, frac.astype(run.dtype))}


@node('ParticleEmitterShapeTransform')
def _shape(run, inst, key):
    """Точка испускателя, к которой частица привязана: место между двумя его костями или сам испускатель."""
    d, (i, f, on) = run.same(run.arg(inst, key, 'bone_index', 1), run.arg(inst, key, 'bone_frac', 1), run.arg(inst, key, 'bone_emitter', 1))
    out = {}
    for head, p in (('', run.env.place), ('last_', run.env.was)):
        a, b = bone_at(run, p, i, np.zeros((1, 1))), bone_at(run, p, i + 1, np.zeros((1, 1)))
        local = np.where(G._yes(on), a + (b - a) * f, 0.0)
        q, s = p.rot[None].astype(run.dtype), p.scale[None].astype(run.dtype)
        w = G.quat_rotate(local * s, G._full(q, len(local))) + p.pos[None].astype(run.dtype)
        out[head + 'translation'], out[head + 'rotation'], out[head + 'scale'] = V(d, w), V(UNI, q), V(UNI, s)
    return out


# ---------- привязка частиц к испускателю: он летит и поворачивается — они за ним

def locks_of(em):
    """Что частицы берут у испускателя (поля lock_*): Enabled — всё время, EmitOnly — только при рождении."""
    on = lambda k: em.get(k) in (True, 'Enabled')
    born = lambda k: em.get(k) in ('Enabled', 'EmitOnly')
    out = {'rotation_bone_fixed': on('lock_rotation_bone_fixed'), 'condition': em.get('lock_condition'), 'inverse': on('inverse_lock_condition')}
    for k in ('translation', 'movement', 'along'):
        out[k], out[k + '_bone'] = on('lock_' + k), on('lock_%s_to_bone' % k)
    for k in ('rotation', 'scale_x', 'scale_y', 'scale_z'):
        out[k], out['emit_' + k] = on('lock_' + k), born('lock_' + k)
        out[k + '_bone'], out['emit_%s_bone' % k] = on('lock_%s_to_bone' % k), born('lock_%s_to_bone' % k)
    return out


@node('ReadParticleEmitterLockFlags')
def _lock_flags(run, inst, key):
    c = run.env.locks.get('condition')
    out = {k: run.uniform(1.0 if v else 0.0) for k, v in run.env.locks.items() if k not in ('condition', 'inverse')}
    return dict(out, condition=run.uniform(4.0 if c is None else float(c)), inverse_condition=run.uniform(1.0 if turned(run) else 0.0))


def turned(run):
    """Условие привязки обратное (inverse_lock_condition): частица держится, пока знак НЕ поднят, — рог костяной стены идёт за своей
    костью из-под пола, пока его не сломали. Связки, снятые раньше, этого поля не знали."""
    return run.lib.recipe > 4 and bool(run.env.locks.get('inverse'))


class _Moment:
    """Место испускателя у каждой частицы: share — какую долю шага она прожила (1 — начало шага, 0 — конец)."""

    def __init__(self, e, share, index, frac):
        n = len(share)
        mix = lambda now, was: now + (was - now) * share
        full = lambda v: np.tile(np.asarray(v, float), (n, 1))
        a, b = e.place, e.was
        self.pos, self.scale = mix(full(a.pos), full(b.pos)), mix(full(a.scale), full(b.scale))
        self.rot = G.quat_slerp(full(a.rot), full(b.rot), share)
        on, turn, size = [], [], []
        for p in (a, b):
            m = len(p.bones)
            i = np.clip(index[:, 0].astype(np.int64), 0, m - 1)
            k = np.minimum(i + 1, m - 1)
            i, k = (m - 1 - i, m - 1 - k) if e.reverse else (i, k)
            way = p.bones[k] - p.bones[i]
            on.append(p.bones[i] + way * frac)
            turn.append(G.quat_mul(full(p.rot), G.quat_between(np.array([[0.0, 0.0, -1.0]]), way * p.scale)))
            size.append(0.01 * np.linalg.norm(way * p.scale, axis=1, keepdims=True) * (1.0 - frac))
        self.point, self.turn, self.size = mix(*on), G.quat_slerp(turn[0], turn[1], share), mix(*size)


def _locked(run, inst, key):
    """Доли шага и оба места испускателя для узлов привязки; какие частицы привязаны."""
    e, n = run.env, run.env.count
    get = lambda name, k=1: G._wide(G._full(run.lift(run.arg(inst, key, name, k), PART), n), k)
    born = G._yes(get('is_respawned'))
    share = np.where(born, np.clip(get('frame_frac'), 0, 1), 1.0)
    index, frac = get('bone_index'), get('bone_frac')
    c = e.locks.get('condition')
    held = np.ones((n, 1), bool) if c is None or not 0 <= int(c) <= 3 else G._yes(get('custom_flag_%d' % int(c))) ^ turned(run)
    return get, born, held, _Moment(e, share, index, frac), _Moment(e, np.zeros((n, 1)), index, frac)


@node('ParticleApplyLockMode')
def _lock_mode(run, inst, key):
    get, born, held, a, b = _locked(run, inst, key)
    lock = run.env.locks
    pos, along, vel, rot, spin = get('position', 3), get('along_dir', 3), get('velocity', 3), get('rotation', 4), get('angular_velocity', 3)
    was = pos, along, vel, rot, spin
    if lock['emit_rotation_bone']:
        rot = np.where(born, G.quat_mul(a.turn, rot), rot)
    if lock['movement_bone']:
        vel, spin = (np.where(born, G.quat_rotate(v, a.turn), v) for v in (vel, spin))
    if lock['translation'] or lock['translation_bone']:
        own = G.quat_rotate(pos - a.pos, G.quat_conj(a.rot)) / np.where(a.scale == 0, 1.0, a.scale)
        if lock['translation_bone']:
            own = own + b.point - a.point
        pos = G.quat_rotate(own * b.scale, b.rot) + b.pos
    by = lambda k: G.quat_mul(b.turn, G.quat_conj(a.turn)) if lock[k + '_bone'] else G.quat_mul(b.rot, G.quat_conj(a.rot))
    if lock['rotation'] or lock['rotation_bone']:
        rot = G.quat_mul(by('rotation'), rot)
    if lock['movement'] or lock['movement_bone']:
        vel, spin = G.quat_rotate(vel, by('movement')), G.quat_rotate(spin, by('movement'))
    if lock['along'] or lock['along_bone']:
        along = G.quat_rotate(along, by('along'))
    out = [np.where(held, x, y) for x, y in zip((pos, along, vel, rot, spin), was)]
    return dict(_pack(position=out[0], along_dir=out[1], velocity=out[2], rotation=out[3], angular_velocity=out[4]), scale=run.arg(inst, key, 'scale', 3))


@node('ParticleApplyLockModeScale')
def _lock_scale(run, inst, key):
    get, born, held, a, b = _locked(run, inst, key)
    lock, scale = run.env.locks, get('scale', 3)
    out = scale.copy()
    for i, k in enumerate(('scale_x', 'scale_y', 'scale_z')):
        for name, x, y in ((k, a.scale[:, i:i + 1], b.scale[:, i:i + 1]), (k + '_bone', a.size, b.size)):
            if name == k and (lock[k + '_bone'] or lock['emit_%s_bone' % k]):
                continue                                          # кость главнее самого испускателя
            if lock['emit_' + name]:
                out[:, i:i + 1] = np.where(born, out[:, i:i + 1] * x, out[:, i:i + 1])
            if lock[name]:
                out[:, i:i + 1] *= np.where(np.abs(x) > 1e-9, y / np.where(np.abs(x) > 1e-9, x, 1.0), 1.0)
    return {'scale': V(PART, np.where(held, out, scale))}


@node('GetVertexGroup')
def _vertex_group(run, inst, key):
    """Место куска в целой сетке: его середина и размер. Поворота у куска неподвижной сетки нет."""
    if run.env.groups is None:
        raise NoNode('сетка без частей')
    pos, size = run.env.groups
    v = run.arg(inst, key, 'index', 1)
    i = np.clip(v.a[:, 0].astype(np.int64), 0, len(pos) - 1)
    return {'position': V(v.d, pos[i].astype(run.dtype)), 'rotation': run.uniform([0.0, 0.0, 0.0, 1.0]), 'scale': V(v.d, size[i].astype(run.dtype)), 'valid': V(v.d, v.a < len(pos))}


NODES['GetVertexGroupBindingPose'] = _vertex_group
NODES['GetVertexGroupCount'] = lambda run, inst, key: {'output': run.uniform(1.0 if run.env.groups is None else len(run.env.groups[0]))}
NODES['DefineVertexGroup'] = lambda run, inst, key: {'connection': run.uniform(0.0)}


# ---------- рождение и жизнь

def _args(run, inst, key, names):
    n = run.env.count
    return [G._full(run.lift(run.arg(inst, key, a, 1), PART), n) for a in names.split()]


def _span(e, s):
    return np.maximum(0.01, e.life[0] + (e.life[1] - e.life[0]) * np.clip(s, 0, 1))


def _pack(**kw):
    return {k: V(PART, a) for k, a in kw.items()}


def _born(e, ratio, dur, alive, can, share, seed):
    """Состояние мест в начале шага: живые идут дальше, мёртвые рождаются, если пора."""
    dead = ~alive | (ratio >= 1) | (ratio < 0)
    new = dead & can
    live = new | (alive & ~dead)
    span = np.where(new, _span(e, seed), dur)
    return _pack(out_respawned=new, out_alive=live, out_particle_duration=span, frame_frac=np.where(new, share, 1.0), might_frame_frac=share,
                 out_lifetime=np.where(new, 0.0, np.where(live, ratio, -1.0)), out_delta=np.where(live, e.dt * np.where(new, share, 1.0) / span, 0.0),
                 can_emit=can, might_respawn=can)


def _leader(e):
    return (np.arange(e.count) % e.group == 0)[:, None]


@node('ComputeParticleLifetimeStateBegin')
def _life_begin(run, inst, key):
    e = run.env
    ratio, s1, s2, s3, dur, alive = _args(run, inst, key, 'lifetime_ratio particle_seed particle_seed2 particle_seed3 particle_duration is_alive')
    alive = G._yes(alive)
    span = np.where(alive, dur, _span(e, s2))
    frame = max(1e-4, e.t1 - e.t0)
    spread = min(max(1.0 - e.burst, 0.0), 1.0)
    pace = 1.0 if e.endless else np.minimum(1.0, e.duration / span)
    due = e.t1 / span >= np.clip(s3, 0, 1) * pace * spread
    start, end = max(0.0, e.t0), e.t1 if e.endless else min(e.t1, e.duration * spread)
    share = 1.0 - np.clip(s2 * min(1.0, e.duration * spread / frame) * max(end - start, 0.0) / frame + (start - e.t0) / frame, 0, 1)
    can = due & (e.endless or e.t0 < e.duration or e.new) & e.emitting & (e.t1 >= 0) & (e.t1 > e.t0) & _leader(e)
    return _born(e, ratio, span, alive, can, share, s1)


@node('ComputeParticlePerSecondBegin')
def _pps_begin(run, inst, key):
    e = run.env
    a = 0.0 if e.new else e.spawned(max(e.t0, 0.0))
    return _in_turn(run, inst, key, a, max(a, e.spawned(max(e.t1, 0.0))))


@node('ComputeParticleLifetimeStateBeginDistributed')
def _apart_begin(run, inst, key):
    """Частицы (у группы — вся группа) рождаются по одной через равные промежутки: все — за apart секунд, потом по кругу."""
    e = run.env
    a, b = (max(t if e.endless else min(t, e.duration), 0.0) * max(e.count // e.group, 1) / e.apart for t in (e.t0, e.t1))
    return _in_turn(run, inst, key, a, max(a, b))


def _in_turn(run, inst, key, a, b):
    """Рождения по порядку мест: к началу шага родилось a, к концу — b (числа дробные)."""
    e = run.env
    ratio, s1, dur, alive = _args(run, inst, key, 'lifetime_ratio particle_seed particle_duration is_alive')
    first, last = math.ceil(a - 1e-9), math.ceil(b - 1e-9)
    rings = max(e.count // e.group, 1)
    mine = (np.arange(e.count) // e.group)[:, None]
    number = first + np.mod(mine - first, rings)                  # номер рождения, который достаётся этому месту
    can = (number < last) & e.emitting & (e.endless or e.t0 < e.duration or e.new) & (e.t1 > e.t0) & (e.t1 >= 0) & _leader(e)
    share = np.clip((b - number) / max(b - a, 1e-5), 0, 1)
    return _born(e, ratio, np.where(G._yes(alive), dur, _span(e, s1)), G._yes(alive), can, share, s1)


@node('ComputeParticleLifetimeStateEnd ComputeParticlePerSecondEnd')
def _life_end(run, inst, key):
    e = run.env
    ratio, delta, dur, seed, share, might, alive, born, can = _args(
        run, inst, key, 'lifetime_ratio lifetime_delta particle_duration particle_seed frame_frac might_frame_frac is_alive is_respawned can_emit')
    alive, born, can = G._yes(alive), G._yes(born), G._yes(can)
    now = ratio + delta
    again = alive & (now >= 1) & can                              # отжила и тут же рождается снова
    span = np.where(again, _span(e, seed), dur)
    late = np.mod(might * e.dt / span + np.mod(now, 1.0), 1.0)
    return _pack(out_lifetime=np.where(again, late, now), out_particle_duration=span, out_frame_frac=np.where(again, might, share),
                 out_alive=np.where(again, True, (alive | born) & (now < 1)), out_respawned=np.where(again, True, born))


@node('ComputeParticleLifetimeStateBroadcast')
def _life_share(run, inst, key):
    """Вся группа живёт по своей первой частице."""
    e = run.env
    lead = np.arange(e.count) // e.group * e.group
    out = {}
    for a, b in (('lifetime_ratio', 'out_lifetime'), ('particle_duration', 'out_particle_duration'), ('frame_frac', 'out_frame_frac'), ('is_alive', 'out_alive'), ('is_respawned', 'out_respawned')):
        out[b] = V(PART, _args(run, inst, key, a)[0][lead])
    no = np.zeros((e.count, 1), bool)
    hid = hidden(e, G._yes(_args(run, inst, key, 'is_culled')[0])) & ~G._yes(out['out_respawned'].a) if run.lib.recipe > 4 else no
    return dict(out, out_culled=V(PART, hid), out_dyn_culled=V(PART, no))


def hidden(env, hid):
    """Кого прячет граф (IsCulled). Спрятан один кусок — игра прячет всю его группу: из 95 костяных игл по четыре куска, каждый из которых
    виден в 55 случаях из 100, целыми встают девять. Порознь — только у испускателя с independent_group_culling."""
    if env.group < 2 or env.alone:
        return hid
    return np.repeat(np.logical_or.reduceat(hid[:, 0], np.arange(0, len(hid), env.group)), env.group)[:len(hid), None]


# ---------- столкновения

@node('RecordCollision')
def _record(run, inst, key):
    e = run.env
    n = e.count
    get = lambda name, k: G._full(run.lift(run.arg(inst, key, name, k), PART), n)
    on = G._yes(get('enable', 1))
    plane, at = get('plane', 4), G._wide(get('position', 3), 3)
    normal = plane[:, :3]
    depth = SINK - ((at * normal).sum(1, keepdims=True) + plane[:, 3:])
    hit = on & (depth > 0)
    had = G._yes(get('has_collision', 1))
    if hit.any():
        e.contacts.append({'at': at, 'normal': normal, 'depth': np.where(hit, depth, 0.0), 'bounce': get('bounciness', 1), 'friction': get('friction', 1),
                           'id': get('collider_id', 1), 'roll': G._yes(get('enable_rolling', 1)), 'on': hit})
    return {'has_collision': V(PART, had | hit)}


@node('IsColliderID')
def _is_collider(run, inst, key):
    i = _args(run, inst, key, 'collider_id')[0]
    out = np.zeros((run.env.count, 1), bool)
    for c in run.env.contacts:
        out |= c['on'] & (c['id'] == i)
    return {'output': V(PART, out)}


@node('GetColliderByID')
def _collider(run, inst, key):
    e = run.env
    i = _args(run, inst, key, 'collider_id')[0]
    out, dist, plane = np.zeros((e.count, 1), bool), np.zeros((e.count, 1)), np.tile([0.0, 0.0, -1.0, 0.0], (e.count, 1))
    for c in e.contacts:
        take = c['on'] & (c['id'] == i) & (~out | (dist > c['depth']))
        dist = np.where(take, c['depth'], dist)
        plane = np.where(take, np.concatenate([c['normal'], -(c['normal'] * c['at']).sum(1, keepdims=True)], 1), plane)
        out |= take
    return {'output': V(PART, out), 'distance': V(PART, dist), 'plane': V(PART, plane)}


def _deepest(contacts, n):
    """Не больше четырёх самых глубоких касаний на частицу."""
    if len(contacts) <= MAX_CONTACTS:
        return contacts
    keys = [k for k in contacts[0]]
    stack = {k: np.stack([c[k] for c in contacts]) for k in keys}
    order = np.argsort(-stack['depth'][:, :, 0], axis=0)[:MAX_CONTACTS]
    return [{k: stack[k][o, np.arange(n)] for k in keys} for o in order]


@node('ParticleIntegration')
def _integrate(run, inst, key):
    e = run.env
    n = e.count
    get = lambda name, k: G._full(G._wide(run.lift(run.arg(inst, key, name, k), PART), k), n).astype(float)
    pos, vel, kin, rot, spin, kspin = get('position', 3), get('velocity', 3), get('kinematic_velocity', 3), get('rotation', 4), get('angular_velocity', 3), get('kinematic_angular_velocity', 3)
    im, it, acc = get('inverse_mass', 1), get('inverse_tensor', 1), get('acceleration', 3)
    dt = get('delta_time', 1)
    allowed = G._yes(get('enable_collision', 1))
    contacts = _deepest(e.contacts, n)
    touched = np.zeros((n, 1), bool)
    hits = []
    for c in contacts:
        touched |= c['on']
        on = (c['on'] & allowed)[:, 0]
        if not on.any():
            continue
        r = c['at'] - pos
        nrm = c['normal']
        t0 = G.unit(np.cross(nrm, np.where(np.abs(nrm[:, :1]) > 0.9, [[0.0, 1.0, 0.0]], [[1.0, 0.0, 0.0]])))
        tensor = np.where(c['roll'], it, 0.0)
        jac = []
        for axis in (nrm, t0, np.cross(t0, nrm)):
            w = np.cross(r, axis)
            jac.append((axis, w, im + tensor * (w * w).sum(1, keepdims=True)))
        hits.append((on[:, None], c, tensor, jac))

    def push(axis, w, k, want, v, a):                      # толчок вдоль axis, после которого точка идёт со скоростью want
        return np.divide(want - (axis * v).sum(1, keepdims=True) - (w * a).sum(1, keepdims=True), k, out=np.zeros((n, 1)), where=k > 0)
    step = acc * dt / ACC_PARTS
    if not hits:
        vel = vel + acc * dt
    else:
        for _i in range(ACC_PARTS):
            vel = vel + step
            for on, c, tensor, jac in hits:
                axis, w, k = jac[0]
                toward = (axis * vel).sum(1, keepdims=True) + (w * spin).sum(1, keepdims=True)
                back = np.maximum(0.0, -c['bounce'] * toward - 1.0)             # медленные удары не отскакивают
                lam = push(axis, w, k, back, vel, spin) * np.clip(c['depth'] / SINK, 0, 1)
                go = on & (lam > 0)
                if not go.any():
                    continue
                v, a = vel + axis * lam * im, spin + w * lam * tensor
                side = [push(*j, 0.0, v, a) for j in jac[1:]]
                size = np.sqrt(side[0] ** 2 + side[1] ** 2)
                hold = np.minimum(1.0, lam * c['friction'] / np.maximum(size, 1e-7))
                for (ax, wx, _k), s in zip(jac[1:], side):
                    v, a = v + ax * s * hold * im, a + wx * s * hold * tensor
                vel, spin = np.where(go, v, vel), np.where(go, a, spin)
    out_v, out_a = np.zeros((n, 3)), np.zeros((n, 3))
    for _j in range(3 if hits else 0):
        for on, c, tensor, (first, *_s) in hits:
            axis, w, k = first
            lam = push(axis, w, k, np.maximum(0.0, c['depth'] - SINK), out_v, out_a)
            go = on & (lam > 0)
            out_v, out_a = np.where(go, out_v + axis * lam * im, out_v), np.where(go, out_a + w * lam * tensor, out_a)
    turn = out_a + (spin + kspin) * dt
    angle = np.linalg.norm(turn, axis=1, keepdims=True)
    new = G.quat_mul(G.quat_axis(turn, angle), rot)
    new = new / np.maximum(np.linalg.norm(new, axis=1, keepdims=True), 1e-12)
    return {'position': V(PART, pos + out_v + (vel + kin) * dt), 'velocity': V(PART, vel), 'rotation': V(PART, new), 'angular_velocity': V(PART, spin), 'collision': V(PART, touched)}


# ---------- испускатель

def kind_of(em):
    """Как испускатель считает частицы: Fixed, Random, PPS или Expression. Слово, под которым это записано, в старых файлах игры — с опечаткой."""
    return em.get('count_type', em.get('count_tye'))


SIGNS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow}
FUNCS = {'min': min, 'max': max, 'mul': lambda *a: math.prod(a), 'lerp': lambda a, b, t: a + (b - a) * t, 'clamp': lambda lo, x, hi: min(max(x, lo), hi),
         'AreaCircle': lambda r: math.pi * r * r}


def reckon(text, known):
    """Число, записанное в файле частиц формулой: имена — из known, функции — FUNCS. Знака умножения между числом, скобкой и именем игра
    не пишет («30Scale», «70(Scale)»), «^» — степень, «a ? b : c» — выбор. Чего здесь нет (величина самого умения — DynamicParam,
    полоса времени — TimelineParam) — ValueError: угадывать нечего."""
    choice = re.fullmatch(r'([^?]+)\?([^:]+):(.+)', (text or '').strip())
    if choice:
        return reckon(choice[2] if reckon(choice[1], known) else choice[3], known)
    out, was = [], ''
    for number, word, sign in re.findall(r'\s*(?:(\d+\.?\d*|\.\d+)|([A-Za-z_]\w*)|(\S))', text or ''):
        now = 'слово' if word else 'число' if number else sign
        if was in ('число', 'слово', ')') and now in ('число', 'слово', '(') and (was, now) != ('слово', '('):
            out.append('*')
        out.append(word or number or {'^': '**'}.get(sign, sign))
        was = now

    def value(x):
        if isinstance(x, ast.Constant) and type(x.value) in (int, float):
            return x.value
        if isinstance(x, ast.Name) and x.id in known:
            return known[x.id]
        if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id in FUNCS and not x.keywords:
            return FUNCS[x.func.id](*map(value, x.args))
        if isinstance(x, ast.BinOp) and type(x.op) in SIGNS:
            return SIGNS[type(x.op)](value(x.left), value(x.right))
        raise ValueError
    try:
        return float(value(ast.parse(' '.join(out), mode='eval').body))
    except (SyntaxError, TypeError, ValueError, ZeroDivisionError):
        raise ValueError('формула частиц %r — такого ещё не было' % text) from None


def count_by(text, groups, place, seed=0.5):
    """Число частиц, записанное формулой: «32*ScaleY» — по тому, во сколько раз объект вытянут, «AreaCircle(3)*Scale» — по размеру круга
    и объекта, «VertexGroup*0.5» — по кускам сетки (пол, разбитый на обломки); Seed — случайное число самого испускателя."""
    big = place.scale if place.full is None else place.full
    known = {'Scale': big[0], 'ScaleX': big[0], 'ScaleY': big[1] * place.pull, 'ScaleZ': big[2], 'Seed': seed, **({} if groups is None else {'VertexGroup': len(groups[0])})}
    return max(int(round(reckon(text, known))), 1)


def apart_of(em, duration):
    """particles_distribution файла: за сколько секунд выходят все частицы, по одной через равные промежутки, — «3.5», «EmitterDuration»,
    «IsInfinite ? MaxParticleDuration : min(MaxParticleDuration, EmitterDuration)». None — такого правила у испускателя нет, время
    рождения у каждой своё, наугад."""
    text = em.get('particles_distribution')
    if text is None:
        return None
    known = {'EmitterDuration': duration, 'MinParticleDuration': em['particle_duration_min'], 'MaxParticleDuration': em['particle_duration_max'], 'IsInfinite': bool(em.get('is_continuous'))}
    return max(reckon(text, known), 1e-3)


def number_of(em, rnd):
    """Сколько частиц в испускателе: число в файле — это число групп (лент, цепочек), в каждой group_size частиц."""
    if em.get('particles_count_max') is not None and kind_of(em) != 'Fixed' and em.get('particles_count') is None:
        lo, hi = em.get('particles_count_min') or 0, em['particles_count_max']
        n = int(round(lo + (hi - lo) * rnd.random()))
    else:
        n = int(em.get('particles_count') or 1)
    g = int(em.get('group_size') or 1)
    return max(n, 1) * g, g


class Emitter(Env):
    """Испускатель, который живёт с мгновения start (часы петли, с). whole — сколько длится событие с названным концом: на него испускатель с
    пометкой scale_emitter_duration растянут, а в секунду рожает, как и прежде. Жизнь частиц событие не меняет и с пометкой
    scale_particle_duration: она о скорости анимации (искры у пастей Зикоатля с ней живут свои 0,4 с, а луч — 3,9)."""

    def __init__(self, lib, em, place, start, seed, end=None, groups=None, texture=None, whole=None):
        super().__init__()
        rnd = np.random.default_rng(seed)
        self.em, self.lib, self.where = em, lib, place
        gap = em.get('interval') or {}
        lo, hi = gap.get('min_start') or 0.0, gap.get('max_start') or 0.0
        self.start = start + lo + (hi - lo) * rnd.random()
        self.end = end
        self.seed = float(rnd.random())
        self.synced = tuple(float(x) for x in rnd.random(2))
        self.duration = max(1e-3, em['emitter_duration_min'] + (em['emitter_duration_max'] - em['emitter_duration_min']) * rnd.random())
        self.life = (em['particle_duration_min'], em['particle_duration_max'])
        if whole and em.get('scale_emitter_duration'):
            self.duration = whole
        self.burst = min(max((em.get('emit_burst') or 0.0) / 100.0, 0.0), 1.0)
        self.reverse, self.endless, self.alone = bool(em.get('reverse_bones')), bool(em.get('is_continuous')), bool(em.get('independent_group_culling'))
        self.groups = groups
        if texture:
            self.texture = texture
        self.rate = None
        pps = kind_of(em) == 'PPS' or em.get('use_pps')
        told = count_by(em.get('particles_count_expr'), groups, place(self.start), self.seed) if kind_of(em) == 'Expression' else None
        if pps:
            c = G.Curve(em['particles_per_second'], lib.recipe > 3)
            x = np.linspace(0, 1, 257)
            y = np.maximum(c.at(x) + (rnd.random() - 0.5) * 2 * c.variance, 0.0)
            self.rate = (x, np.concatenate([[0.0], np.cumsum((y[1:] + y[:-1]) / 2) / 256]) * self.duration)
            self.group = int(em.get('group_size') or 1)
            alive = max(self.life[1] / self.duration, 1.0) if self.endless else 1.0      # у бесконечного живы и рождённые на прежних кругах
            self.count = (int(math.ceil(self.rate[1][-1] * alive)) + 1) * self.group
        else:
            per = int(em.get('group_size') or 1) if lib.recipe > 4 else 1      # формула, как и число, считает цепочки: «3–4 по 29 звеньев»
            self.count, self.group = number_of(em, rnd) if told is None else (told * per, per)
        laws = lib.material(em['update_material'])
        # Замершая частица (InfiniteParticles) места не отдаёт, пока жив испускатель, а мест у игры столько, сколько живёт разом: 4 в секунду по 0,3 с — два.
        if pps and lib.recipe > 3 and any(i.graph.path.lower().endswith('/infiniteparticles.fxgraph') for i in laws):
            self.count = max(int(math.ceil(y.max() * self.life[1] - 1e-6)), 1) * self.group
        self.apart = None if pps or lib.recipe < 4 else apart_of(em, self.duration)
        names = ['update_base'] + (['update_group_%d' % (1 << (self.group - 1).bit_length())] if self.group > 1 else [])
        names += ['seed', 'lifetime_pps' if pps else 'lifetime_distributed' if self.apart else 'lifetime_default']
        self.locks = locks_of(em)
        held = [k for k, v in self.locks.items() if v and k not in ('condition', 'inverse')]
        names += (['emit_once'] if em.get('emit_once') else []) + ['spawn']
        names += ['update_lock_mode2'] if any('scale' not in k for k in held) else []
        names += ['update_lock_scale2'] if any('scale' in k for k in held) else []
        names += ['update_vertex_group'] if groups is not None else []
        names += ['integrate']
        self.run = G.Run(lib, lib.engine(*names) + laws, {}, self)
        self.line_at = None                        # величины, которые по времени меняет сам объект (Thing.values): часы петли → {имя: значение}
        self.beat = [(gap.get('min_' + k) or 0.0, gap.get('max_' + k) or 0.0) for k in ('active', 'pause')] if lib.recipe > 2 else [(0.0, 0.0)] * 2
        self.turns, self.rnd = [0.0], np.random.default_rng([*np.atleast_1d(seed), 1])      # когда работа сменяется паузой и обратно
        self.stored = {'phase': np.full((self.count, 1), -1.0)}
        self.blank = {'spawn_index': 1, 'emitter_uid': 1, 'seed': 1}
        self.new = True
        self.t1 = -1.0
        self.done = False

    def spawned(self, t):
        rounds = math.floor(t / self.duration) if self.endless else 0
        return float(rounds * self.rate[1][-1] + np.interp(t / self.duration - rounds, *self.rate))

    def default(self, run, name):
        return run.uniform(0.0)

    def works(self, a, b):
        """Рожает ли испускатель на отрезке a–b (с от его начала). interval в файле — сколько он работает и сколько молчит, каждый раз
        наугад от и до; без пауз работает всё время."""
        if self.beat[1][1] <= 0:
            return True
        while self.turns[-1] <= b:
            lo, hi = self.beat[(len(self.turns) - 1) % 2]
            self.turns.append(self.turns[-1] + max(lo + (hi - lo) * self.rnd.random(), 1e-3))
        i = bisect.bisect_right(self.turns, a) - 1
        return i % 2 == 0 or self.turns[i + 1] < b                  # работа короче шага — всё равно один шаг

    def advance(self, now):
        """Довести испускатель до мгновения now (часы петли)."""
        if now < self.start or self.done:
            return
        t = now - self.start
        while self.t1 < t - 1e-6:
            nxt = min(t, max(self.t1, 0.0) + STEP) if not self.new else min(t, STEP)
            self._step(max(self.t1, 0.0), max(nxt, 1e-6))

    def _step(self, a, b):
        self.t0, self.t1, self.dt = a, b, b - a
        self.time = self.start + b
        on = self.end is None or self.start + a < self.end
        self.emitting = on and self.works(a, b)
        self.place, self.was = self.where(self.start + b), self.where(self.start + a)
        self.contacts = []
        if self.line_at:
            self.lines = self.line_at(self.time)
        run = self.run
        run.clear()
        run.state.clear()
        if len(self.stored) == 1:                       # первые нули: графы читают память до первой записи
            self.stored = _Blank(self.stored, self.count)
        run.stages(G.SIM_STAGES)
        out = {}
        for inst in run.insts:
            for k in inst.graph.free:
                if k[0] != 'WriteParticleData' or inst.dead:
                    continue
                for var, links in inst.graph.links[k].items():
                    out[var] = np.array(G._full(run.lift(run.gather(inst, links, 4), PART), self.count))
        self.stored = out
        self.new = False
        # рождает только работающий испускатель (can в _life_begin и _in_turn): живых нет, а его срок или событие кончились — дальше не изменится ничего
        if not (out['phase'] >= 0).any() and (not on or self.t1 >= self.duration and (not self.endless or self.em.get('emit_once'))):
            self.done = True

    def snapshot(self):
        """Живые частицы (целыми группами): величины памяти строками, номера мест."""
        if self.new:
            return None
        live = self.stored['phase'][:, 0] >= 0
        if self.group > 1:
            live = np.repeat(np.logical_or.reduceat(live, np.arange(0, self.count, self.group)), self.group)[:self.count]
        if not live.any():
            return None
        at = np.flatnonzero(live)
        return {'data': {k: a[at] for k, a in self.stored.items()}, 'index': at, 'total': self.count, 't0': self.t0, 't1': self.t1, 'place': self.place, 'time': self.time,
                'emitting': self.emitting, **({'lines': self.lines} if self.line_at else {})}


class _Blank(dict):
    """Память, в которую ещё не писали: любое имя — нули."""

    SIZE = {'pos': 3, 'velocity': 3, 'kinematic_velocity': 3, 'rotation': 4, 'angular_velocity': 3, 'along_direction': 3, 'scale': 3, 'color': 4, 'spawn_uvs': 2}

    def __init__(self, first, n):
        super().__init__({k: np.zeros((n, s)) for k, s in self.SIZE.items()})
        for k in ('emitter_phase', 'custom_data', 'uniform_scale', 'update_speed', 'particle_duration', 'bone_frac', 'emitter_uid', 'spawn_index', 'bone_index', 'collision',
                  'ever_collided', 'bone_emitter', 'mesh_emitter', 'is_spawned', 'is_respawned', 'is_culled', 'is_culled_frame', 'is_dyn_culled', 'want_dyn_culled',
                  'was_dyn_triggered', 'custom_flag_0', 'custom_flag_1', 'custom_flag_2', 'custom_flag_3', 'seed', 'inverse_mass', 'inverse_tensor', 'size'):
            self[k] = np.zeros((n, 1))
        self.update(first)
