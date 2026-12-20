"""Создать отдельный файл с эталонной геометрией для повторных измерений."""
import math
from pathlib import Path
import sys

import bpy


def mesh(name, points, faces=((0, 1, 2),)):
    data = bpy.data.meshes.new(name)
    data.from_pydata(points, [], faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def create(path):
    if path.exists() or path.suffix != ".blend":
        raise ValueError("Укажите новый файл .blend")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 0, 2

    base = [(-4, -3, 0), (4, -3, 0), (0, 5, 0)]
    plate = mesh("Плита", base)
    wedge = mesh("Клин", [(-.5, 0, 1), (.5, 0, 1), (0, 0, .25)])
    # На 0 верхняя и нижняя точки с одной стороны, на 1 вершина в плоскости,
    # на 2 два ребра проходят через неё в точках (±0.1, 0, 0).
    wedge.shape_key_add(name="Основа")
    tip = wedge.shape_key_add(name="Кончик")
    tip.data[2].co.z = -.25
    for frame, value in enumerate((0, .5, 1)):
        tip.value = value
        tip.keyframe_insert(data_path="value", frame=frame)

    pivot = bpy.data.objects.new("Ось", None)
    scene.collection.objects.link(pivot)
    pivot.location = (3, 4, 5)
    pivot.rotation_euler.x = math.pi / 2
    pivot.scale = (2, 1, .5)
    plate.parent = wedge.parent = pivot
    # После сортировки имён эта копия стоит перед клином, исходная плита после.
    barrier = plate.copy()
    barrier.name = "Барьер"
    scene.collection.objects.link(barrier)
    for frame, scale in ((0, 0), (2, 1)):
        barrier.scale = (scale,) * 3
        barrier.keyframe_insert(data_path="scale", frame=frame)

    # Боковое ребро общее. У почти параллельной грани отклонение меньше допуска.
    mesh("Ребро", [*base[:2], (0, -3, 2)]).parent = pivot
    mesh("Наклон", [(-1, 0, 1e-6), (1, 0, -1e-6), (0, 1, 0)]).parent = pivot
    mesh("Пусто", [], [])
    # Обе грани пересекаются по отрезку с концами на границах обеих.
    mesh("Сечение A", [(-2, 0, -1), (2, 0, -1), (0, 0, 1)])
    mesh("Сечение B", [(-2, -1, 0), (2, -1, 0), (0, 1, 0)])

    bpy.ops.mesh.primitive_cube_add(size=2)
    shell = bpy.context.object
    shell.name = "Оболочка"
    mesh("Внутри", [(0, 0, 0), (.1, 0, 0), (0, .1, 0)])
    # Модификатор убирает все грани только на среднем кадре.
    part = mesh("Секция", [(-.5, 0, 0), (.5, 0, 0), (0, 0, 2)])
    mask = part.modifiers.new("Маска", 'MASK')
    mask.vertex_group = part.vertex_groups.new(name="Группа").name
    for frame in range(3):
        mask.show_viewport = frame == 1
        mask.keyframe_insert(data_path="show_viewport", frame=frame)

    other = mesh("Декор", base)
    other.location.x = 40
    paint = bpy.data.materials.new("Краска")
    for obj in (plate, other):
        obj.data.materials.append(paint)
    scene.frame_set(0)
    bpy.ops.wm.save_as_mainfile(filepath=str(path))


if __name__ == "__main__":
    create(Path(sys.argv[sys.argv.index("--") + 1]).resolve())
