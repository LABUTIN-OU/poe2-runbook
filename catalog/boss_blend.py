# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Снимок модели босса — скрипт для Blender без окна (его запускает catalog/boss_pics.py):

    blender -b --factory-startup -t 2 -P catalog/boss_blend.py -- <папка> <снимок.png> <свет> [ширина высота отстояние [поворот]]

<папка> — mesh.npz и текстуры tex<N>.png (boss_pics.export); у материала со свечением — ещё emit<N>.png и его сила
(emit, emit_k в mesh.npz). Есть в mesh.npz frame (вершины тела) — камера строится по ним, а рамка тела в кадре (точки,
x0 y0 x1 y1) пишется рядом со снимком: <снимок>.box.json; вещь в руках может уйти за край. Cycles на процессоре, фон прозрачный, камера 3/4 спереди чуть сверху (поворот 200°, наклон
20°: как у пробы). <свет> — во сколько раз свет ярче пробы (небо 0,8 и солнце 4,0 — сила света растёт в столько же
раз). Есть в mesh.npz coat — тело с материалами (boss_coat.py: металл, блеск, рельеф, порог шерсти) и светом сзади, как в петлях
ударов (boss_clips_blend.py). Кадр — ширина × высота точек (по умолчанию 480 × 600, как у пробы), камера — на отстоянии в столько размеров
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
YAW, PITCH = float(argv[6]) if len(argv) > 6 else 200.0, 20.0

d = np.load(folder / 'mesh.npz')
pos, uv, faces, mats = d['pos'], d['uv'], d['faces'], d['mats']
textures = [str(t) for t in d['textures']]
cutout = list(d['cutout'])
emit = [str(t) for t in d['emit']] if 'emit' in d.files else [''] * len(textures)
emit_k = list(d['emit_k']) if 'emit_k' in d.files else [0.0] * len(textures)
COATS = json.loads(str(d['coat'])) if 'coat' in d.files else []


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
    if COATS:
        coat_on(nt, bsdf, tn, COATS[i])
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
far = 0.0 if 'whole' in d.files else 0.5      # whole — вещь, которую боссу даёт бой, видна вся: у клинка вершин мало, и его конец резало
lo, hi = np.percentile(body, far, axis=0), np.percentile(body, 100.0 - far, axis=0)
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

dist = size * away
cam.clip_start = dist / 200.0            # дальняя граница по умолчанию (1000) резала крупных боссов
cam.clip_end = dist * 4.0
p, a = math.radians(PITCH), math.radians(YAW)
co.location = centre + Vector((math.sin(a) * math.cos(p), -math.cos(a) * math.cos(p), math.sin(p))) * dist
co.rotation_euler = (centre - co.location).to_track_quat('-Z', 'Y').to_euler()
so.rotation_euler = (math.radians(45), 0, a + math.radians(30))
if COATS:                                # свет сзади-сверху очерчивает тёмную шерсть и железо — как в петлях
    back = bpy.data.lights.new('rim', 'SUN')
    back.energy, back.color, back.angle = 3.0 * light, (0.80, 0.90, 1.0), math.radians(12)
    bo = bpy.data.objects.new('rim', back)
    scene.collection.objects.link(bo)
    bo.rotation_euler = (math.radians(62), 0, a + math.radians(155))
scene.render.filepath = out
if 'frame' in d.files:
    bpy.context.view_layer.update()
    uv = np.array([world_to_camera_view(scene, co, Vector(v))[:2] for v in body.tolist()])
    box = [float(uv[:, 0].min() * width), float((1 - uv[:, 1].max()) * height),
           float(uv[:, 0].max() * width), float((1 - uv[:, 1].min()) * height)]
    Path(out + '.box.json').write_text(json.dumps({'box': box}), encoding='utf-8')
bpy.ops.render.render(write_still=True)
print('RENDERED', out)
