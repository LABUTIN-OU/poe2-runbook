# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Петля удара босса — скрипт для Blender без окна (его запускает catalog/boss_clips.py, по 60 кадров за запуск):

    blender -b --factory-startup -t <потоки> -P catalog/boss_clips_blend.py -- <папка> <папка кадров> <свет> <сторона>
        <с кадра> <до кадра> <потоки> <наклон> <камера.json> <floor,follow | -> [check]

<папка> — anim.npz петли (boss_clips.export: frames — кадры × вершины × 3 в осях Blender; uv, faces, mats, textures,
cutout; pulse — начала метки «нельзя заблокировать», с; tv / ta / tf и смещения tv_off / tf_off — ленты следов по
кадрам; root — перемещение тела по кадрам; cut — то, что ниже пола, не видно; look — два кадра для check) и текстуры
tex<N>.png. <камера.json> — {look, dist, size}: камера связки,
одна на все её петли (boss_clips.fit_camera — кадр по всем ударам). Вид — принятый автором прогон пробы out-v3:
Cycles на процессоре, 16 лучей на точку, шумодав; камера сверху под <наклон> (40°), поворот 200°; свет — как у
картинок боссов, ярче пробы в <свет> раз; фон прозрачный (рамку впечатывает boss_clips.encode).
- floor: пол — тёмное пятно с еле видной сеткой (клетка — 0,3 размера кадра), гаснет внутри кадра; тень ложится на
  него; без floor земля только ловит тень;
- follow: камера едет за перемещением тела (root), пятно пола — за камерой, сетка стоит на месте (пол бежит);
- метка «нельзя заблокировать» (unblockable.epk игры: проход skin_pulse_01_R1 по всей модели) — красное свечение по
  краям силуэта (френель × рваный шум), 1 с с начала метки, сила — полуволна синуса, край от тонкого к широкому;
- следы взмахов — лента на кадр, светлая полупрозрачная (прозрачность — атрибут вершин), тени не даёт;
- cut: у босса, который стоит в земле или ныряет, всё, что ниже пола, прозрачно (и тени не даёт) — пол бледный и сам
  его не закрывает.
Кадры — <папка кадров>/f0000.png … (с <с кадра> до <до кадра>, не включая). check — в конце ещё два снимка одной
фигуры (без пола и следов, 160 × 160): <папка>/check-0.png и check-1.png (кадры look, без него — первый и средний) — по ним
boss_clips.py проверяет, что фигура не пустая и не тёмная. В конце — строка RENDERED."""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1:]
folder, out_dir, light = Path(argv[0]).resolve(), Path(argv[1]).resolve(), float(argv[2])
side = int(argv[3])
start, stop, threads = int(argv[4]), int(argv[5]), int(argv[6])
PITCH = float(argv[7])
CAMERA = json.loads(Path(argv[8]).read_text(encoding='utf-8'))
OPTS = set(argv[9].split(',')) if argv[9] != '-' else set()
CHECK = len(argv) > 10 and argv[10] == 'check'
YAW = float(CAMERA.get('yaw', 200.0))       # поворот камеры связки (boss_clips.yaw_of)
HALF = math.tan(math.atan(18.0 / 50.0))          # полуширина кадра на единицу глубины (объектив 50 мм, кадр 36 мм)
CHECK_SIDE = 160

d = np.load(folder / 'anim.npz')
frames, uv, faces, mats = d['frames'], d['uv'], d['faces'], d['mats']
textures = [str(t) for t in d['textures']]
cutout = list(d['cutout'])
PULSE = d['pulse']
FPS = float(d['fps'])
ROOT = d['root']
EYE = d['eye'] if 'eye' in d.files else ROOT             # путь камеры: вплотную за телом или с запаздыванием (boss_clips.lagged)
CLIMB = d['climb'] if 'climb' in d.files else None      # подъём камеры за взлетевшим телом (boss_clips.climb_of)
TV, TA, TF, TV_OFF, TF_OFF = d['tv'], d['ta'], d['tf'], d['tv_off'], d['tf_off']
CUT = 'cut' in d.files and bool(d['cut'])
LOOK = [int(x) for x in d['look']] if 'look' in d.files else [0, len(frames) // 2]
TRAIL_COLOR = [float(x) for x in d['tcol']] if 'tcol' in d.files else (0.86, 0.82, 0.74)
PULSE_NODES = []
RIM = 3.0                                       # сила света сзади (только у тел с материалами, coat)
COATS = json.loads(str(d['coat'])) if 'coat' in d.files else []      # материалы тела: металл, блеск, рельеф, порог (boss_coat.py)


def coat_on(nt, bsdf, tn, own):
    """Материал тела из boss_coat.dress: шероховатость и металл, рельеф, порог прозрачности, блик волос своего цвета."""
    def picture(name, raw=True):
        n = nt.nodes.new('ShaderNodeTexImage')
        n.image = bpy.data.images.load(str(folder / name))
        n.image.alpha_mode = 'NONE'
        if raw:
            n.image.colorspace_settings.name = 'Non-Color'
        return n
    if 'edge' in own:                       # как в игре: точка плотнее порога — сплошная, реже — её нет
        cut = nt.nodes.new('ShaderNodeMath')
        cut.operation = 'GREATER_THAN'
        nt.links.new(tn.outputs['Alpha'], cut.inputs[0])
        cut.inputs[1].default_value = own['edge']
        nt.links.new(cut.outputs[0], bsdf.inputs['Alpha'])
    if 'rm' in own:
        two = nt.nodes.new('ShaderNodeSeparateColor')
        nt.links.new(picture(own['rm']).outputs['Color'], two.inputs['Color'])
        nt.links.new(two.outputs['Red'], bsdf.inputs['Roughness'])
        nt.links.new(two.outputs['Green'], bsdf.inputs['Metallic'])
    bump = None
    if 'normal' in own:
        bump = nt.nodes.new('ShaderNodeNormalMap')
        bump.uv_map = 'UV'
        nt.links.new(picture(own['normal']).outputs['Color'], bump.inputs['Color'])
        nt.links.new(bump.outputs['Normal'], bsdf.inputs['Normal'])
    if 'spec' in own:
        out = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')
        shine = nt.nodes.new('ShaderNodeBsdfAnisotropic')
        nt.links.new(picture(own['spec'], False).outputs['Color'], shine.inputs['Color'])
        nt.links.new(two.outputs['Red'], shine.inputs['Roughness'])
        shine.inputs['Anisotropy'].default_value = 0.6
        if bump:
            nt.links.new(bump.outputs['Normal'], shine.inputs['Normal'])
        both = nt.nodes.new('ShaderNodeAddShader')
        nt.links.new(bsdf.outputs[0], both.inputs[0])
        nt.links.new(shine.outputs[0], both.inputs[1])
        holes = nt.nodes.new('ShaderNodeMixShader')
        clear = nt.nodes.new('ShaderNodeBsdfTransparent')
        if 'edge' in own:
            nt.links.new(cut.outputs[0], holes.inputs['Fac'])
            bsdf.inputs['Alpha'].default_value = 1.0
            for link in list(bsdf.inputs['Alpha'].links):
                nt.links.remove(link)
        else:
            holes.inputs['Fac'].default_value = 1.0
        nt.links.new(clear.outputs[0], holes.inputs[1])
        nt.links.new(both.outputs[0], holes.inputs[2])
        nt.links.new(holes.outputs[0], out.inputs['Surface'])


def cut_at_floor(nt):
    """Материал виден только выше пола: перед выходом — смесь с прозрачным по высоте точки."""
    out = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')
    was = out.inputs['Surface'].links[0].from_socket
    geo = nt.nodes.new('ShaderNodeNewGeometry')
    xyz = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(geo.outputs['Position'], xyz.inputs['Vector'])
    up = nt.nodes.new('ShaderNodeMath')
    up.operation = 'GREATER_THAN'
    nt.links.new(xyz.outputs['Z'], up.inputs[0])
    up.inputs[1].default_value = 0.0
    clear = nt.nodes.new('ShaderNodeBsdfTransparent')
    mix = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(up.outputs[0], mix.inputs['Fac'])
    nt.links.new(clear.outputs[0], mix.inputs[1])
    nt.links.new(was, mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs['Surface'])


for ob in list(bpy.data.objects):
    bpy.data.objects.remove(ob, do_unlink=True)

me = bpy.data.meshes.new('boss')
me.from_pydata(frames[0].astype(np.float64).tolist(), [], faces.tolist())
me.update()
uvl = me.uv_layers.new(name='UV')
li = np.empty(len(me.loops), dtype=np.int64)
me.loops.foreach_get('vertex_index', li)
uvl.data.foreach_set('uv', uv[li].astype(np.float32).ravel())
me.polygons.foreach_set('material_index', mats.astype(np.int32))
me.shade_smooth()
ob = bpy.data.objects.new('boss', me)
bpy.context.scene.collection.objects.link(ob)

for i, name in enumerate(textures):
    m = bpy.data.materials.new('m%d' % i)
    if not m.node_tree:                  # Blender 5: у нового материала граф узлов уже есть
        m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes['Principled BSDF']
    img = bpy.data.images.load(str(folder / name))
    tn = nt.nodes.new('ShaderNodeTexImage')
    tn.image = img
    nt.links.new(tn.outputs['Color'], bsdf.inputs['Base Color'])
    if cutout[i]:                       # альфа режет дырки только у материалов с проверкой альфы
        nt.links.new(tn.outputs['Alpha'], bsdf.inputs['Alpha'])
    else:
        img.alpha_mode = 'NONE'
    bsdf.inputs['Roughness'].default_value = 0.8
    if COATS:
        coat_on(nt, bsdf, tn, COATS[i])
    if PULSE.size:
        # метка «нельзя заблокировать»: красное свечение по краям силуэта (френель), разовое, 1 с — как skin_pulse игры
        out = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')
        lw = nt.nodes.new('ShaderNodeLayerWeight')
        lw.inputs['Blend'].default_value = 0.5
        pw = nt.nodes.new('ShaderNodeMath')
        pw.operation = 'POWER'
        nt.links.new(lw.outputs['Facing'], pw.inputs[0])
        pw.inputs[1].default_value = 1.0
        # рваная текстура, как шум noise_stringy игры (переназначение 0,16…1)
        nz = nt.nodes.new('ShaderNodeTexNoise')
        nz.inputs['Scale'].default_value = 9.0
        nz.inputs['Detail'].default_value = 3.0
        mr = nt.nodes.new('ShaderNodeMapRange')
        nt.links.new(nz.outputs['Fac'], mr.inputs['Value'])
        mr.inputs['From Min'].default_value = 0.35
        mr.inputs['From Max'].default_value = 0.65
        mr.inputs['To Min'].default_value = 0.16
        mr.inputs['To Max'].default_value = 1.0
        rim = nt.nodes.new('ShaderNodeMath')
        rim.operation = 'MULTIPLY'
        nt.links.new(pw.outputs[0], rim.inputs[0])
        nt.links.new(mr.outputs['Result'], rim.inputs[1])
        mul = nt.nodes.new('ShaderNodeMath')
        mul.operation = 'MULTIPLY'
        nt.links.new(rim.outputs[0], mul.inputs[0])
        mul.inputs[1].default_value = 0.0
        em = nt.nodes.new('ShaderNodeEmission')
        em.inputs['Color'].default_value = (1.0, 0.03, 0.02, 1.0)
        nt.links.new(mul.outputs[0], em.inputs['Strength'])
        add = nt.nodes.new('ShaderNodeAddShader')
        nt.links.new(out.inputs['Surface'].links[0].from_socket, add.inputs[0])
        nt.links.new(em.outputs[0], add.inputs[1])
        nt.links.new(add.outputs[0], out.inputs['Surface'])
        PULSE_NODES.append((pw, mul))
    if CUT:
        cut_at_floor(nt)
    me.materials.append(m)

# камера связки (boss_clips.fit_camera): цель, отстояние, размер кадра по всем ударам
p, a = math.radians(PITCH), math.radians(YAW)
look = np.array(CAMERA['look'], dtype=np.float64)
dist, size = float(CAMERA['dist']), float(CAMERA['size'])
centre = Vector(look.tolist())

ground = bpy.data.meshes.new('ground')
g = size * 6
ground.from_pydata([(-g, -g, 0), (g, -g, 0), (g, g, 0), (-g, g, 0)], [], [(0, 1, 2, 3)])
gob = bpy.data.objects.new('ground', ground)
gob.location = (float(centre.x), float(centre.y), 0.0)
if CUT:                                 # босс стоит в земле у края кадра, вперёд бьёт дальше: пятно — между ним и целью
    gob.location = (float(centre.x) / 2, float(centre.y) / 2, 0.0)
OVAL = None if CUT else CAMERA.get('spot')      # босс бьёт далеко вперёд и под круглым пятном стоял бы в темноте (boss_clips.light_spot)
if OVAL:
    gob.location = (float(OVAL['at'][0]), float(OVAL['at'][1]), 0.0)
FLOOR_FADE = None
gob.is_shadow_catcher = 'floor' not in OPTS
bpy.context.scene.collection.objects.link(gob)
if 'floor' in OPTS:
    # пол: тёмное пятно с еле видной сеткой, к краям уходит в прозрачность; тень босса ложится на него
    fm = bpy.data.materials.new('floor')
    if not fm.node_tree:
        fm.use_nodes = True
    fnt = fm.node_tree
    fb = fnt.nodes['Principled BSDF']
    fb.inputs['Roughness'].default_value = 0.95
    tco = fnt.nodes.new('ShaderNodeTexCoord')
    mp = fnt.nodes.new('ShaderNodeMapping')
    fnt.links.new(tco.outputs['Object'], mp.inputs['Vector'])
    cell = size * 0.3                                   # клетка пола — около трети размера кадра
    mp.inputs['Scale'].default_value = (1.0 / cell, 1.0 / cell, 1.0)
    br = fnt.nodes.new('ShaderNodeTexBrick')
    fnt.links.new(mp.outputs['Vector'], br.inputs['Vector'])
    br.inputs['Color1'].default_value = (0.012, 0.013, 0.016, 1)
    br.inputs['Color2'].default_value = (0.012, 0.013, 0.016, 1)
    br.inputs['Mortar'].default_value = (0.03, 0.032, 0.038, 1)
    br.inputs['Mortar Size'].default_value = 0.012
    br.inputs['Scale'].default_value = 1.0
    br.inputs['Brick Width'].default_value = 1.0
    br.inputs['Row Height'].default_value = 1.0
    br.offset = 0.0
    fnt.links.new(br.outputs['Color'], fb.inputs['Base Color'])
    gr = fnt.nodes.new('ShaderNodeTexGradient')
    gr.gradient_type = 'SPHERICAL'
    mp2 = fnt.nodes.new('ShaderNodeMapping')
    fnt.links.new(tco.outputs['Object'], mp2.inputs['Vector'])
    # пятно пола гаснет внутри кадра (видимая полуширина на расстоянии цели) и едет за камерой — сетка остаётся на месте
    FADE = 0.85 * HALF * dist
    mp2.inputs['Scale'].default_value = (1.0 / FADE, 1.0 / FADE, 1.0)
    FLOOR_FADE = (mp2, FADE)
    if OVAL:
        mp2.vector_type = 'TEXTURE'     # сдвиг, поворот и полуоси самого пятна, а не точек пола
        mp2.inputs['Scale'].default_value = (float(OVAL['long']), FADE, 1.0)
        mp2.inputs['Rotation'].default_value = (0.0, 0.0, float(OVAL['turn']))
        FLOOR_FADE = (mp2, -1.0)
    fnt.links.new(mp2.outputs['Vector'], gr.inputs['Vector'])
    fnt.links.new(gr.outputs['Fac'], fb.inputs['Alpha'])
    ground.materials.append(fm)

scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.cycles.device = 'CPU'
scene.cycles.samples = 64                # на 16 пробах полупрозрачный пол рябил точками
scene.cycles.use_denoising = True
if CUT:
    scene.cycles.transparent_max_bounces = 128      # под полом много прозрачных слоёв: на 8-м луч гас чёрной точкой
scene.render.threads_mode = 'FIXED'
scene.render.threads = threads
scene.render.film_transparent = True
scene.render.use_persistent_data = True  # текстуры и материалы между кадрами не собираются заново: кадр тот же, быстрее
scene.render.resolution_x = side
scene.render.resolution_y = side
scene.view_settings.view_transform = 'Standard'

world = bpy.data.worlds.new('w')
world.use_nodes = True
world.node_tree.nodes['Background'].inputs['Color'].default_value = (0.35, 0.35, 0.38, 1)
world.node_tree.nodes['Background'].inputs['Strength'].default_value = 0.8 * light
scene.world = world
if COATS:
    # железу нужно что отражать: в отражениях вместо ровного серого — тёмный низ и свет сверху; на саму окраску тел это не влияет
    wnt = world.node_tree
    was = wnt.nodes['Background']
    way = wnt.nodes.new('ShaderNodeTexCoord')
    up = wnt.nodes.new('ShaderNodeSeparateXYZ')
    wnt.links.new(way.outputs['Generated'], up.inputs['Vector'])
    ramp = wnt.nodes.new('ShaderNodeValToRGB')
    span = wnt.nodes.new('ShaderNodeMapRange')
    wnt.links.new(up.outputs['Z'], span.inputs['Value'])
    span.inputs['From Min'].default_value, span.inputs['From Max'].default_value = -1.0, 1.0
    wnt.links.new(span.outputs['Result'], ramp.inputs['Fac'])
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[0].color = 0.45, (0.02, 0.02, 0.025, 1)
    ramp.color_ramp.elements[1].position, ramp.color_ramp.elements[1].color = 0.95, (0.9, 0.92, 1.0, 1)
    seen = wnt.nodes.new('ShaderNodeBackground')
    wnt.links.new(ramp.outputs['Color'], seen.inputs['Color'])
    seen.inputs['Strength'].default_value = 0.8 * light
    ray = wnt.nodes.new('ShaderNodeLightPath')
    pick = wnt.nodes.new('ShaderNodeMixShader')
    wnt.links.new(ray.outputs['Is Glossy Ray'], pick.inputs['Fac'])
    wnt.links.new(was.outputs[0], pick.inputs[1])
    wnt.links.new(seen.outputs[0], pick.inputs[2])
    wnt.links.new(pick.outputs[0], next(n for n in wnt.nodes if n.type == 'OUTPUT_WORLD').inputs['Surface'])

sun = bpy.data.lights.new('sun', 'SUN')
sun.energy = 4.0 * light
so = bpy.data.objects.new('sun', sun)
scene.collection.objects.link(so)

cam = bpy.data.cameras.new('cam')
cam.lens = 50
co = bpy.data.objects.new('cam', cam)
scene.collection.objects.link(co)
scene.camera = co
cam.clip_start = dist / 200.0            # дальняя граница по умолчанию (1000) резала крупных боссов
cam.clip_end = dist * 4.0
co.location = centre + Vector((math.sin(a) * math.cos(p), -math.cos(a) * math.cos(p), math.sin(p))) * dist
CAM0 = co.location.copy()
co.rotation_euler = (centre - co.location).to_track_quat('-Z', 'Y').to_euler()
so.rotation_euler = (math.radians(45), 0, a + math.radians(30))
if COATS:
    # свет сзади-сверху очерчивает тёмную шерсть и железо на тёмном полу; светит только телу — пол тот же, что у всех боссов
    back = bpy.data.lights.new('rim', 'SUN')
    back.energy, back.color, back.angle = RIM * light, (0.80, 0.90, 1.0), math.radians(12)
    bo = bpy.data.objects.new('rim', back)
    scene.collection.objects.link(bo)
    bo.rotation_euler = (math.radians(62), 0, a + math.radians(155))
    only = bpy.data.collections.new('body')
    only.objects.link(ob)
    bo.light_linking.receiver_collection = only

out_dir.mkdir(parents=True, exist_ok=True)
trail_ob = None
if len(TF):
    tm = bpy.data.materials.new('trail')
    if not tm.node_tree:
        tm.use_nodes = True
    tnt = tm.node_tree
    for n in list(tnt.nodes):
        if n.type != 'OUTPUT_MATERIAL':
            tnt.nodes.remove(n)
    tout = next(n for n in tnt.nodes if n.type == 'OUTPUT_MATERIAL')
    at = tnt.nodes.new('ShaderNodeAttribute')
    at.attribute_name = 'alpha'
    tem = tnt.nodes.new('ShaderNodeEmission')
    tem.inputs['Color'].default_value = (*TRAIL_COLOR, 1.0)
    tem.inputs['Strength'].default_value = 1.0
    ttr = tnt.nodes.new('ShaderNodeBsdfTransparent')
    tmx = tnt.nodes.new('ShaderNodeMixShader')
    tnt.links.new(at.outputs['Fac'], tmx.inputs['Fac'])
    tnt.links.new(ttr.outputs[0], tmx.inputs[1])
    tnt.links.new(tem.outputs[0], tmx.inputs[2])
    tnt.links.new(tmx.outputs[0], tout.inputs['Surface'])
    if CUT:
        cut_at_floor(tnt)
    trail_ob = bpy.data.objects.new('trail', bpy.data.meshes.new('trail0'))
    trail_ob.visible_shadow = False
    bpy.context.scene.collection.objects.link(trail_ob)


def trail_frame(i):
    a0, a1 = int(TV_OFF[i]), int(TV_OFF[i + 1])
    f0, f1 = int(TF_OFF[i]), int(TF_OFF[i + 1])
    tme = bpy.data.meshes.new('trail%d' % i)
    if f1 > f0:
        tme.from_pydata(TV[a0:a1].astype(np.float64).tolist(), [], (TF[f0:f1] - a0).tolist())
        tme.update()
        attr = tme.attributes.new('alpha', 'FLOAT', 'POINT')
        attr.data.foreach_set('value', TA[a0:a1].astype(np.float32))
        tme.materials.append(bpy.data.materials['trail'])
    old = trail_ob.data
    trail_ob.data = tme
    bpy.data.meshes.remove(old)


def pulse_at(t):
    """(сила, ширина края) свечения в мгновение t: каждая метка — 1 с; сила — полуволна синуса, край от тонкого к
    широкому (свечение идёт от краёв внутрь, как в игре)"""
    best = (0.0, 1.0)
    for t0 in PULSE:
        u = t - float(t0)
        if 0.0 <= u <= 1.0:
            k = math.sin(math.pi * u)
            if k > best[0]:
                best = (k, 3.0 - 1.6 * u)
    return best


def pose(i):
    me.vertices.foreach_set('co', frames[i].astype(np.float32).ravel())
    me.update()
    if 'follow' in OPTS:
        co.location = CAM0 + Vector(EYE[i].astype(np.float64).tolist())     # камера едет за боссом: пол бежит
        if CLIMB is not None:
            co.location.z += float(CLIMB[i])
        if FLOOR_FADE is not None:
            fm2, fr = FLOOR_FADE
            fm2.inputs['Location'].default_value = (-float(EYE[i][0]) / fr, -float(EYE[i][1]) / fr, 0.0)
    if trail_ob is not None:
        trail_frame(i)
    if PULSE_NODES:
        k, edge = pulse_at(i / FPS)
        for pw, mul in PULSE_NODES:
            pw.inputs[1].default_value = edge
            mul.inputs[1].default_value = 3.0 * k


for i in range(start, min(stop, len(frames))):
    pose(i)
    scene.render.filepath = str(out_dir / ('f%04d.png' % i))
    bpy.ops.render.render(write_still=True)

if CHECK:
    # одна фигура: без пола, следов и метки; мелко и быстро — для проверки «пустая / тёмная»
    gob.hide_render = True
    if trail_ob is not None:
        trail_ob.hide_render = True
    scene.render.resolution_x = scene.render.resolution_y = CHECK_SIDE
    scene.cycles.samples = 8
    for n, i in enumerate(LOOK):
        pose(i)
        for pw, mul in PULSE_NODES:
            mul.inputs[1].default_value = 0.0
        scene.render.filepath = str(folder / ('check-%d.png' % n))
        bpy.ops.render.render(write_still=True)
print('RENDERED', start, min(stop, len(frames)))
