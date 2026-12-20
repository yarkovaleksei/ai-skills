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
    scene.frame_start, scene.frame_end = 0, 6

    base = [(-4, -3, 0), (4, -3, 0), (0, 5, 0)]
    plate = mesh("Плита", base)
    wedge = mesh("Клин", [(-.5, 0, 1), (.5, 0, 1), (0, 0, .25)])
    wedge.vertex_groups.new(name="Конец").add([2], 1, 'REPLACE')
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

    # Боковая поверхность шнура проходит сквозь плиту внутри её контура.
    cord = bpy.data.curves.new("Шнур", "CURVE")
    cord.dimensions = "3D"
    cord.bevel_depth = .125
    line = cord.splines.new("POLY")
    line.points.add(1)
    line.points[0].co, line.points[1].co = (0, 0, -1, 1), (0, 0, 1, 1)
    obj = bpy.data.objects.new("Шнур", cord)
    scene.collection.objects.link(obj)
    obj.parent = pivot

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
    # Модификатор убирает все грани на 1 и 3. Второй пропуск внутри одного плана.
    part = mesh("Секция", [(-.5, 0, 0), (.5, 0, 0), (0, 0, 2)])
    mask = part.modifiers.new("Маска", 'MASK')
    mask.vertex_group = part.vertex_groups.new(name="Группа").name
    for frame in range(5):
        mask.show_viewport = frame in (1, 3)
        mask.keyframe_insert(data_path="show_viewport", frame=frame)

    other = mesh("Декор", base)
    other.location.x = 40
    paint = bpy.data.materials.new("Краска")
    for obj in (plate, other):
        obj.data.materials.append(paint)
    clothing()
    joints(scene)
    cameras(scene)
    platform(scene)
    scene.frame_set(0)
    bpy.ops.wm.save_as_mainfile(filepath=str(path))


def clothing():
    # Только первые три вершины должны быть под тканью, четвёртая открыта.
    body = mesh("Манекен", [(-.5, -.5, 0), (.5, -.5, 0), (0, .5, 0), (3, .5, 0)],
                [(0, 1, 2), (2, 1, 3)])
    body.vertex_groups.new(name="Спина").add([0, 1, 2], 1, 'REPLACE')
    cloth = mesh("Накидка", [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [(0, 1, 2, 3)])
    body.location.x = cloth.location.x = 20
    cloth.scale.z = 4
    for frame, z in enumerate((.125, -.125, .03125, .5, .125)):
        cloth.location.z = z
        cloth.location.x = 20.75 if frame == 4 else 20
        cloth.keyframe_insert(data_path="location", frame=frame)


def joints(scene):
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = .01
    floor = mesh("Настил", [(-2, -.5, 0), (2, -.5, 0), (2, .5, 0), (-2, .5, 0)],
                 [(0, 1, 2, 3)])
    floor.location = (3, 12, 5)
    floor.rotation_euler.x = math.pi / 4
    floor.scale = (2, 1, .5)
    warped = mesh("Изгиб", [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, .1)], [(3, 2, 1, 0)])
    warped.parent = floor
    # Полосы пересекаются крестом. У стойки выбрана нижняя грань куба.
    bpy.ops.mesh.primitive_cube_add(size=2)
    post = bpy.context.object
    post.name = "Стойка"
    post.parent = floor
    post.scale = (.25, 1, 1)
    # Зазоры в BU равны половине локальных смещений. На 3 общее ребро,
    # на 4 разрыв в проекции, на 5 наклон, на 6 вырожденный масштаб.
    for frame, dz in enumerate((0, .25, -.0625, 0, 0, 0, 0)):
        post.location = (2.25 if frame == 3 else 3 if frame == 4 else 0, 0, 1 + dz)
        post.rotation_euler.x = .1 if frame == 5 else 0
        post.scale.z = 0 if frame == 6 else 1
        for key in ("location", "rotation_euler", "scale"):
            post.keyframe_insert(data_path=key, frame=frame)


def platform(scene):
    # Две наклонные площадки движутся вместе. Их локальные начала различаются.
    deck = bpy.data.objects.new("Тележка", None)
    scene.collection.objects.link(deck)
    deck.scale = (2, 1, .5)
    deck.rotation_euler.x = math.pi / 4
    other = bpy.data.objects.new("Прицеп", None)
    scene.collection.objects.link(other)
    other.parent = deck
    other.location.x = 2
    sole = mesh("Стопа.001", [(-.5, -.5, 0), (.5, -.5, 0), (0, 1, 0)])
    sole.parent = deck
    mesh("Стопа.002", [(0, 0, 0), (1, 0, 0), (0, 1, 0)]).parent = other
    for frame in range(7):
        deck.location = (-20 + frame, frame, frame)
        deck.rotation_euler.z = frame * math.pi / 4
        deck.keyframe_insert(data_path="location", frame=frame)
        deck.keyframe_insert(data_path="rotation_euler", frame=frame)
        # 0 → 1 без сдвига, 2 → 3 сдвиг на 0,5 BU, на 4 отрыв на 0,1 BU.
        sole.location = (0 if frame < 3 else .25, 0, .2 if frame == 4 else 0)
        sole.keyframe_insert(data_path="location", frame=frame)
    scene.timeline_markers.new("Повтор", frame=6).camera = scene.timeline_markers["Деталь"].camera


def cameras(scene):
    # Отдельная площадка. У первой камеры на глубине 4 рамка ±4 × ±2,
    # у второй на любой глубине ±2 × ±1. Вторая смещена вправо на 2.
    scene.render.resolution_x = scene.render.resolution_y = 500
    scene.render.pixel_aspect_x = 2
    for frame, name, mode, x in [(0, "Общая", "PERSP", 100), (2, "Деталь", "ORTHO", 102)]:
        data = bpy.data.cameras.new(name)
        data.type, data.lens, data.sensor_width = mode, 18, 36
        data.ortho_scale = 4
        data.clip_start, data.clip_end = 1, 8
        cam = bpy.data.objects.new(name, data)
        scene.collection.objects.link(cam)
        cam.location.x = x
        scene.timeline_markers.new(name, frame=frame).camera = cam
        if not frame:
            scene.camera = cam

    # Одинаковая проекция на 0 и 1. Щит закрывает метку на 1 и её левый край на 2.
    def panel(name, x, z, radius):
        part = mesh(name, [(-radius, -radius, 0), (radius, -radius, 0),
                           (radius, radius, 0), (-radius, radius, 0)], [(0, 1, 2, 3)])
        part.location = (x, 0, z)
        return part

    panel("Метка", 101, -4, .5)
    panel("Перед срезом", 101, -.5, 2)
    shield = panel("Щит", 100.5, -2, .4)
    for frame, x in enumerate((110, 100.5, 100.5)):
        shield.location.x = x
        shield.keyframe_insert(data_path="location", frame=frame)
    panel("Фон", 100, -9, 8)
    panel("Край", 104, -4, 1)
    panel("Справа", 106, -4, 1)
    panel("Позади", 100, 1, 1)
    mesh("Срез", [(99, 0, -2), (100, 1, -3), (100, 0, 1)])
    mesh("Полотно", [(90, -8, -6), (110, -8, -6), (100, 12, -6)])
    # Габариты пересекают кадр, а сами треугольники по обе стороны от него.
    mesh("Части", [(94, 0, -4), (95, 0, -4), (95, 1, -4),
                   (106, 0, -4), (105, 0, -4), (105, 1, -4)], [(0, 1, 2), (3, 4, 5)])


if __name__ == "__main__":
    create(Path(sys.argv[sys.argv.index("--") + 1]).resolve())
