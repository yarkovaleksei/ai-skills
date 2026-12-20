"""Хват стаканов и ручки зонта, передача жгута или монеты на ладони."""
import argparse
from math import asin, cos, pi, sin
from pathlib import Path
import sys

import bpy
from mathutils import Quaternion, Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from grip import at_axis, coin_seats, finger_pose, interpolate, key_pose, shaft_grip, shape_bundle


# Местные оси кисти. От запястья к пальцам −X, сгиб вокруг Z.
FINGERS = {"Большой": .012, "Указательный": .027, "Средний": .009,
           "Безымянный": -.009, "Мизинец": -.027}
BASE_Y = .027
LENGTH = .034
PAD = .007
THICKNESS = .015
WRIST = .064


def material(name, color):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    return mat


def box(name, parent, center, size, mat, bone=None):
    bpy.ops.mesh.primitive_cube_add(size=1)
    obj = bpy.context.object
    obj.name = name
    obj.data.materials.append(mat)
    obj.dimensions = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.parent = parent
    if bone:
        obj.parent_type = 'BONE'
        obj.parent_bone = bone
    obj.location = center
    bevel = obj.modifiers.new("Кромка", 'BEVEL')
    bevel.width = .002
    bevel.segments = 3


def hand(side):
    skin = material("Кисть", (.78, .42, .24))
    cloth = material("Ткань", (.06, .16, .29))
    data = bpy.data.armatures.new("Шарниры")
    rig = bpy.data.objects.new("Запястье", data)
    bpy.context.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.rotation_mode = 'QUATERNION'
    signs = {name: -side if name == "Большой" else side for name in FINGERS}
    bpy.ops.object.mode_set(mode='EDIT')
    for name, z in FINGERS.items():
        first = data.edit_bones.new(name)
        first.head = (-.048, signs[name] * BASE_Y, z)
        first.tail = first.head - Vector((LENGTH, 0, 0))
        second = data.edit_bones.new(name + ".опора")
        second.parent = first
        second.use_connect = True
        second.head = first.tail
        second.tail = second.head - Vector((.038, 0, 0))
        for bone in (first, second):
            bone.align_roll(Vector((0, 0, 1)))
    bpy.ops.object.mode_set(mode='OBJECT')
    box("Ладонь", rig, (-.023, 0, 0), (.058, .066, .068), skin)
    box("Рукав", rig, (.05, 0, 0), (.096, .074, .076), cloth)
    for bone in rig.pose.bones:
        bone.rotation_mode = 'QUATERNION'
        # Начало дочерней сетки в Blender находится на конце кости.
        box(bone.name, rig, (0, -bone.length / 2, 0),
            (2 * PAD, bone.length + .002, THICKNESS), skin, bone.name)
    neutral = {bone.name: bone.rotation_quaternion.copy() for bone in rig.pose.bones}
    return rig, signs, neutral


def fingers(neutral, signs, radii, spread):
    # В хвате ось второй фаланги параллельна касательной на расстоянии PAD от стенки.
    turns = {}
    for name, sign in signs.items():
        angle = asin((radii[name] + PAD - BASE_Y) / LENGTH)
        turns[name] = Quaternion((0, 0, 1), -sign * (angle + spread))
        turns[name + ".опора"] = Quaternion((0, 0, 1), sign * angle)
    return finger_pose(neutral, turns)


def axis(name):
    root = bpy.data.objects.new(name, None)
    root.empty_display_size = .02
    bpy.context.collection.objects.link(root)
    root.rotation_mode = 'QUATERNION'
    return root


def cylinder(root, label, radius, length, z, mat):
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=radius, depth=length)
    obj = bpy.context.object
    obj.name = root.name + "." + label
    obj.data.materials.append(mat)
    obj.parent = root
    obj.location = (0, 0, z)


def cup(name, radius, height, y, mat):
    root = axis(name)
    root.location.y = y
    root.scale = (radius, radius, height)
    cylinder(root, "Корпус", 1, 1, .5, mat)
    cylinder(root, "Крышка", 1.08, .08, 1.04, mat)
    return root


def tube(root, name, points, radius, mat):
    curve = bpy.data.curves.new(name, 'CURVE')
    curve.dimensions = '3D'
    curve.bevel_depth = radius
    curve.bevel_resolution = 4
    curve.use_fill_caps = True
    line = curve.splines.new('POLY')
    line.points.add(len(points) - 1)
    for point, co in zip(line.points, points):
        point.co = (*co, 1)
    obj = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(obj)
    obj.parent = root
    curve.materials.append(mat)
    return curve


def umbrella():
    root = axis("Зонт")
    rubber = material("Резина", (.05, .2, .22))
    wrap = material("Обмотка", (.98, .51, .08))
    radius = .027
    cylinder(root, "Стержень", .012, .16, .14, material("Сталь", (.35, .39, .46)))
    length = .120
    cylinder(root, "Рукоять", radius, length, 0, rubber)
    radii = dict.fromkeys(FINGERS, radius)
    outer, width = .030, .012
    for label, z in (("Верхнее кольцо", .010), ("Нижнее кольцо", -.027)):
        cylinder(root, label, outer, width, z, wrap)
        for finger, height in FINGERS.items():
            if abs(height - z) <= width / 2:
                radii[finger] = outer

    # Конец крюка возвращается на высоту пальцев с дальней стороны оси.
    angles = [pi * i / 32 for i in range(33)]
    points = [(0, 0, -length / 2)] + [(.065 * (cos(a) - 1), 0, -.075 - .065 * sin(a)) for a in angles]
    points.append((-.130, 0, .018))
    tube(root, "Крюк", points, radius, rubber)
    span = (min(FINGERS.values()) - THICKNESS / 2, max(FINGERS.values()) + THICKNESS / 2)
    offset = shaft_grip((-length / 2, length / 2), span, 0, (radius + WRIST, 0))
    return root, radii, offset


def ease(value):
    t = min(1, max(0, value))
    return t * t * (3 - 2 * t)


def cycle(signs, neutral, obj, azimuth, start, radii, grip):
    opened = fingers(neutral, signs, radii, .45)
    held = fingers(neutral, signs, radii, 0)
    for t in range(45):
        lift = sin(pi * min(1, max(0, (t - 14) / 16))) ** 2
        obj.location.z = .09 * lift
        obj.rotation_quaternion = Quaternion((0, 0, 1), .6 * lift) @ Quaternion((1, 0, 0), .25 * lift)
        for channel in ("location", "rotation_quaternion"):
            obj.keyframe_insert(data_path=channel, frame=start + t)
        retreat = .13 * (1 - ease(t / 8) + ease((t - 36) / 8))
        offset = (grip[0] + retreat, grip[1], grip[2])
        # Каналы предмета только что заданы. Матрица сцены ещё не пересчитана.
        free = at_axis(obj.matrix_basis, azimuth, offset, opened)
        closed = at_axis(obj.matrix_basis, azimuth, offset, held)
        pose = interpolate(free, closed, ease((t - 8) / 6) - ease((t - 30) / 6))
        yield pose


def cups(signs, neutral):
    def take(obj, azimuth, start):
        radius, _, height = obj.scale
        offset = (radius + WRIST, 0, height / 2)
        return list(cycle(signs, neutral, obj, azimuth, start, dict.fromkeys(FINGERS, radius), offset))

    small = cup("Эспрессо", .030, .085, -.16, material("Бирюза", (.04, .52, .48)))
    large = cup("Чай", .040, .120, .16, material("Охра", (.94, .53, .08)))
    first = take(small, -pi / 8, 0)
    second = take(large, pi / 8, 56)
    change = [interpolate(first[-1], second[0], ease(t / 12)) for t in range(1, 12)]
    return first + change + second


def handover(side):
    root = axis("Жгут")
    points, profile = [], []
    hands = []
    for direction, peaks in ((1, (.024, .027, .032, .030)), (-1, (.030, .024, .032, .027))):
        center = -.045 * direction
        rig, signs, neutral = hand(side * direction)
        # Между опорами радиус убывает. Большой и средний сходятся на одном сечении.
        radii = dict(zip(("Мизинец", "Безымянный", "Средний", "Указательный"), peaks))
        for name, radius in radii.items():
            z = center + FINGERS[name]
            points.extend([(0, 0, z - .009), (0, 0, z)])
            profile.extend([.021, radius])
        points.append((0, 0, center + .036))
        profile.append(.021)
        radii["Большой"] = radii["Средний"]
        hands.append((rig, signs, neutral, radii, center))
    curve = tube(root, "Шнур", points, .030, material("Плетение", (.06, .48, .42)))
    shape_bundle(curve, profile)

    for t in range(45):
        progress = ease(t / 44)
        root.location = (0, .16 * (progress - .5), .06 * sin(pi * progress))
        root.rotation_quaternion = Quaternion((1, 0, 0), .3 * sin(pi * progress))
        for channel in ("location", "rotation_quaternion"):
            root.keyframe_insert(data_path=channel, frame=t)
        for i, (rig, signs, neutral, radii, center) in enumerate(hands):
            # Обратный порядок раскрытия и отвода даёт подход и смыкание второй кисти.
            phase = t if i == 0 else 44 - t
            retreat = .13 * ease((phase - 30) / 10)
            spread = .45 * ease((phase - 24) / 6)
            pose = at_axis(root.matrix_basis, i * pi, (.094 + retreat, 0, center),
                           fingers(neutral, signs, radii, spread))
            key_pose(rig, pose, t)


def coins_on_palm(side):
    rig, _, neutral = hand(side)
    # Местная Y кисти после разворота направлена по нормали к ладони с учётом стороны.
    up = Quaternion((1, 0, 0), side * pi / 2)
    turns = {name: Quaternion() for name in neutral}
    turns["Большой"] = Quaternion((1, 0, 0), .85) @ Quaternion((0, 0, 1), -side * .36)
    opened = finger_pose(neutral, turns)
    plane = axis("Плоскость ладони")
    fare = [(0, 0, .016, .003)]
    change = [(0, -.014, .011, .002), (0, .014, .012, .0024)]
    # Исключаем скругление ладони и места у оснований пальцев и рукава.
    area = (.020, .030)
    seats = coin_seats(area, fare) + coin_seats(area, change)
    disks = []
    for name, (_, _, radius, depth), color in zip(
            ("Оплата", "Сдача 1", "Сдача 2"), fare + change,
            ((.92, .53, .09), (.54, .69, .76), (.81, .32, .12))):
        disk = axis(name)
        cylinder(disk, "Диск", radius, depth, 0, material(name, color))
        disks.append(disk)

    for t in range(49):
        turn = ease((t - 34) / 14)
        plane.location = (0, -.08 * (1 - ease(t / 8)), .06 + .035 * turn)
        plane.rotation_quaternion = Quaternion((0, 0, 1), side * .7 * turn)
        for channel in ("location", "rotation_quaternion"):
            plane.keyframe_insert(data_path=channel, frame=t)
        pose = at_axis(plane.matrix_basis, 0, (.023, 0, -.033), opened, up)
        key_pose(rig, pose, t)
        for i, (disk, seat) in enumerate(zip(disks, seats)):
            # Вне ладони траектории задаёт постановка. Второй руки в пробе нет.
            if i == 0:
                lift = ease((t - 8) / 6)
                travel = ease((t - 14) / 6)
            else:
                lift = 1 - ease((t - 24 - 2 * i) / 6)
                travel = 1 - ease((t - 20) / 6)
            parked = Vector((.14 if i == 0 else -.14, seat.y, .06 + seat.z + .045))
            above = plane.matrix_basis @ (seat + Vector((0, 0, .045 * lift)))
            disk.location = above.lerp(parked, travel)
            disk.rotation_quaternion = Quaternion() if i == 0 else plane.rotation_quaternion
            for channel in ("location", "rotation_quaternion"):
                disk.keyframe_insert(data_path=channel, frame=t)


def single_hand(side, use_umbrella):
    rig, signs, neutral = hand(side)
    if use_umbrella:
        obj, radii, offset = umbrella()
        poses = list(cycle(signs, neutral, obj, 0, 0, radii, offset))
    else:
        poses = cups(signs, neutral)
    for frame, pose in enumerate(poses):
        key_pose(rig, pose, frame)
    return len(poses) - 1


def build(side, use_umbrella=False, bundle=False, coins=False):
    if coins:
        coins_on_palm(side)
        last = 48
    elif bundle:
        handover(side)
        last = 44
    else:
        last = single_hand(side, use_umbrella)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 0, last
    scene.frame_set(42 if coins else 22)
    # В стандартном виде Blender пробы занимают малую часть окна.
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            view = area.spaces.active
            distance = .77 if use_umbrella else 1.1
            view.region_3d.view_distance = .42 if coins else distance
            view.region_3d.view_location = (0, 0, .07) if coins else (.08, 0, .1)
            view.shading.color_type = 'MATERIAL'
            view.overlay.show_overlays = False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--side", choices=("right", "left"), default="right")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--coins", action="store_true", help="Оплата и сдача на открытой ладони")
    modes.add_argument("--bundle", action="store_true", help="Передача жгута, --side задаёт отдающую руку")
    modes.add_argument("--umbrella", action="store_true", help="Хват ручки зонта вместо двух стаканов")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if not bpy.app.background or bpy.data.filepath:
        parser.error("Запустите пример в отдельном фоновом Blender без открытого файла")
    path = args.output.absolute()
    if path.suffix != ".blend" or path.exists() or path.is_symlink() or not path.parent.is_dir():
        parser.error("Нужен новый файл .blend в существующем каталоге")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build(1 if args.side == "right" else -1, args.umbrella, args.bundle, args.coins)
    bpy.ops.wm.save_as_mainfile(filepath=str(path), check_existing=True)
