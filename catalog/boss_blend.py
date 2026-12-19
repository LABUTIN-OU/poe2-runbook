# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Снимок модели босса — скрипт для Blender без окна (его запускает catalog/boss_pics.py):

    blender -b --factory-startup -t 2 -P catalog/boss_blend.py -- <папка> <снимок.png> <свет> [ширина высота отстояние]

<папка> — mesh.npz и текстуры tex<N>.png (boss_pics.export); у материала со свечением — ещё emit<N>.png и его сила
(emit, emit_k в mesh.npz). Есть в mesh.npz frame (вершины тела) — камера строится по ним, а рамка тела в кадре (точки,
x0 y0 x1 y1) пишется рядом со снимком: <снимок>.box.json; вещь в руках может уйти за край. Cycles на процессоре, фон прозрачный, камера 3/4 спереди чуть сверху (поворот 200°, наклон
20°: как у пробы). <свет> — во сколько раз свет ярче пробы (небо 0,8 и солнце 4,0 — сила света растёт в столько же
раз). Кадр — ширина × высота точек (по умолчанию 480 × 600, как у пробы), камера — на отстоянии в столько размеров
модели (по умолчанию 2,6). В конце — строка RENDERED <путь>."""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1:]
folder, out, light = Path(argv[0]).resolve(), str(Path(argv[1]).resolve()), float(argv[2])
width = int(argv[3]) if len(argv) > 3 else 480
height = int(argv[4]) if len(argv) > 4 else 600
away = float(argv[5]) if len(argv) > 5 else 2.6
YAW, PITCH = 200.0, 20.0

d = np.load(folder / 'mesh.npz')
pos, uv, faces, mats = d['pos'], d['uv'], d['faces'], d['mats']
textures = [str(t) for t in d['textures']]
cutout = list(d['cutout'])
emit = [str(t) for t in d['emit']] if 'emit' in d.files else [''] * len(textures)
emit_k = list(d['emit_k']) if 'emit_k' in d.files else [0.0] * len(textures)

for ob in list(bpy.data.objects):
    bpy.data.objects.remove(ob, do_unlink=True)

me = bpy.data.meshes.new('boss')
me.from_pydata(pos.tolist(), [], faces.tolist())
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
    if emit[i]:                          # свечение материала (слой GlowAdd по его таблице цвета)
        em = bpy.data.images.load(str(folder / emit[i]))
        em.colorspace_settings.name = 'Non-Color'
        en = nt.nodes.new('ShaderNodeTexImage')
        en.image = em
        nt.links.new(en.outputs['Color'], bsdf.inputs['Emission Color'])
        bsdf.inputs['Emission Strength'].default_value = float(emit_k[i])
    me.materials.append(m)

# кадр: высота и середина модели (редкие далёкие вершины камеру не двигают); кадр по телу — по вершинам тела
body = pos[d['frame']] if 'frame' in d.files else pos
lo, hi = np.percentile(body, 0.5, axis=0), np.percentile(body, 99.5, axis=0)
centre = Vector(((lo + hi) / 2).tolist())
size = float(np.max(hi - lo))

scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.cycles.device = 'CPU'
scene.cycles.samples = 48
scene.cycles.use_denoising = True
scene.render.threads_mode = 'FIXED'
scene.render.threads = 2
scene.render.film_transparent = True
scene.render.resolution_x = width
scene.render.resolution_y = height
scene.view_settings.view_transform = 'Standard'

world = bpy.data.worlds.new('w')
world.use_nodes = True
world.node_tree.nodes['Background'].inputs['Color'].default_value = (0.35, 0.35, 0.38, 1)
world.node_tree.nodes['Background'].inputs['Strength'].default_value = 0.8 * light
scene.world = world

sun = bpy.data.lights.new('sun', 'SUN')
sun.energy = 4.0 * light
so = bpy.data.objects.new('sun', sun)
scene.collection.objects.link(so)

cam = bpy.data.cameras.new('cam')
cam.lens = 50
co = bpy.data.objects.new('cam', cam)
scene.collection.objects.link(co)
scene.camera = co

dist = size * away
cam.clip_start = dist / 200.0            # дальняя граница по умолчанию (1000) резала крупных боссов
cam.clip_end = dist * 4.0
p, a = math.radians(PITCH), math.radians(YAW)
co.location = centre + Vector((math.sin(a) * math.cos(p), -math.cos(a) * math.cos(p), math.sin(p))) * dist
co.rotation_euler = (centre - co.location).to_track_quat('-Z', 'Y').to_euler()
so.rotation_euler = (math.radians(45), 0, a + math.radians(30))
scene.render.filepath = out
if 'frame' in d.files:
    bpy.context.view_layer.update()
    uv = np.array([world_to_camera_view(scene, co, Vector(v))[:2] for v in body.tolist()])
    box = [float(uv[:, 0].min() * width), float((1 - uv[:, 1].max()) * height),
           float(uv[:, 0].max() * width), float((1 - uv[:, 1].min()) * height)]
    Path(out + '.box.json').write_text(json.dumps({'box': box}), encoding='utf-8')
bpy.ops.render.render(write_still=True)
print('RENDERED', out)
