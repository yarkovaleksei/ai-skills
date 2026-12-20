"""Проверка сохранённой пробы по геометрии шарниров и предметов."""
from math import hypot, pi
from pathlib import Path
import sys
import unittest

import bpy
from mathutils import Quaternion, Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from grip import Pose, at_cup, coin_seats, finger_pose, interpolate, key_pose, shaft_grip, shape_bundle


EPS = 1e-6
Z = Vector((0, 0, 1))
HEIGHTS = {"Большой": .012, "Указательный": .027, "Средний": .009,
           "Безымянный": -.009, "Мизинец": -.027}


def clearance(part, center, axis, radius):
    # Только для этой модели. Z каждого бруска параллельна оси цилиндра.
    # Расстояние от оси до охватывающего прямоугольника даёт нижнюю границу.
    inverse = part.matrix_world.inverted()
    assert (inverse.to_3x3() @ axis - Z).length < EPS
    p = inverse @ center
    dx, dy = [max(0, abs(p[i]) - part.dimensions[i] / 2) for i in (0, 1)]
    return hypot(dx, dy) - radius


def on_surface(obj, world):
    ok, point, _, _ = obj.closest_point_on_mesh(obj.matrix_world.inverted() @ world)
    return ok and (obj.matrix_world @ point - world).length < EPS


class GripTest(unittest.TestCase):
    def support(self, frame, pad, surface, target, positions, first):
        self.assertTrue(on_surface(surface, target), (frame, surface.name))
        self.assertTrue(on_surface(pad, target), (frame, pad.name))
        # Одна точка фаланги остаётся у одной точки предмета при наклоне.
        pos = pad.matrix_world.inverted() @ target
        if first:
            positions[pad.name] = pos
        self.assertLess((pos - positions[pad.name]).length, EPS)


class Example(GripTest):
    def test_motion(self):
        scene = bpy.context.scene
        rig = scene.objects["Запястье"]
        self.assertEqual(len(rig.children), 12)
        sign = 1 if sys.argv[-1] == "right" else -1
        pad_positions = {}
        for frame in range(101):
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            parts = {obj.name: obj.evaluated_get(graph) for obj in rig.children}
            for obj in (rig, *parts.values()):
                self.assertLess((obj.matrix_world.to_scale() - Vector((1, 1, 1))).length, EPS)
            for name, start, radius, height, yaw in (
                    ("Эспрессо", 0, .030, .085, -pi / 8), ("Чай", 56, .040, .120, pi / 8)):
                t = frame - start
                cup = scene.objects[name]
                body = scene.objects[name + ".Корпус"].evaluated_get(graph)
                lid = scene.objects[name + ".Крышка"].evaluated_get(graph)
                center = cup.matrix_world.translation
                turn = cup.matrix_world.to_quaternion()
                axis = turn @ Z
                self.assertAlmostEqual(body.dimensions.x, 2 * radius, delta=EPS)
                self.assertAlmostEqual(body.dimensions.z, height, delta=EPS)
                self.assertAlmostEqual(lid.dimensions.x, 2.16 * radius, delta=EPS)
                bottom = (lid.matrix_world.translation - center).dot(axis) - lid.dimensions.z / 2
                self.assertAlmostEqual(bottom, height, delta=EPS)
                for part in parts.values():
                    if not 0 <= t <= 44:
                        # У второго стакана ось может отличаться. Отделяем его целиком
                        # по расстоянию до оси с запасом на половину диагонали бруска.
                        distance = (part.matrix_world.translation - center).xy.length
                        self.assertGreater(distance, part.dimensions.length / 2 + 1.08 * radius)
                        self.assertLess((axis - Z).length, EPS)
                        continue
                    gap = clearance(part, center, axis, radius)
                    self.assertGreaterEqual(gap, -EPS, (frame, name, part.name))
                    if not 14 <= t <= 30 or not part.name.endswith(".опора"):
                        self.assertGreater(gap, EPS, (frame, name, part.name))
                    top = (part.matrix_world.translation - center).dot(axis) + part.dimensions.z / 2
                    self.assertTrue(top < height or gap > .08 * radius)
                if not 0 <= t <= 44:
                    continue
                wrist = turn.inverted() @ (rig.matrix_world.translation - center)
                local = Quaternion(Z, -yaw) @ wrist
                self.assertAlmostEqual(local.y, 0, delta=EPS)
                self.assertAlmostEqual(local.z, height / 2, delta=EPS)
                if t != 0:
                    if t <= 8:
                        self.assertLess(local.x, previous_x)
                    elif t > 36:
                        self.assertGreater(local.x, previous_x)
                previous_x = local.x
                if 8 <= t <= 36:
                    self.assertAlmostEqual(local.x, radius + .064, delta=EPS)
                if t in (0, 44):
                    self.assertAlmostEqual(local.x, radius + .194, delta=EPS)
                if t == 22:
                    self.assertAlmostEqual(center.z, .09, delta=EPS)
                    self.assertGreater(axis.angle(Z), .24)
                if 14 <= t <= 30:
                    for finger, z in HEIGHTS.items():
                        side = -sign if finger == "Большой" else sign
                        support = Vector((0, side * radius, height / 2 + z))
                        target = center + turn @ (Quaternion(Z, yaw) @ support)
                        pad = parts[finger + ".опора"]
                        self.support(frame, pad, body, target, pad_positions, t == 14)

    def test_thumb_displaced(self):
        scene = bpy.context.scene
        scene.frame_set(22)
        cup = scene.objects["Эспрессо"]
        center = cup.matrix_world.translation
        axis = cup.matrix_world.to_quaternion() @ Z
        pad = scene.objects["Большой.опора"]
        old = pad.location.copy()
        self.addCleanup(setattr, pad, "location", old)
        # Сдвиг вдоль местной X фаланги меняет глубину опоры без смены позы.
        sign = 1 if sys.argv[-1] == "right" else -1
        for delta in (-.002, .002):
            pad.location.x = old.x - sign * delta
            bpy.context.view_layer.update()
            self.assertAlmostEqual(clearance(pad, center, axis, .030), delta, delta=EPS)
            support = Vector((0, -sign * .030, .0425 + .012))
            target = center + cup.matrix_world.to_quaternion() @ (Quaternion(Z, -pi / 8) @ support)
            self.assertFalse(on_surface(pad, target))

    def test_pose(self):
        # Доворот осей чужого скелета не должен менять точку запястья.
        bpy.context.scene.frame_set(0)
        cup = bpy.context.scene.objects["Чай"]
        pose = at_cup(cup.matrix_world, pi / 2, (.1, 0, 0), {}, Quaternion(Z, pi / 2))
        self.assertLess((pose.wrist - cup.location - Vector((0, .1, 0))).length, EPS)
        self.assertLess((pose.rotation @ Vector((1, 0, 0)) + Vector((1, 0, 0))).length, EPS)
        base = {"Большой": Quaternion((1, 0, 0), .3)}
        turns = {"Большой": Quaternion(Z, .6)}
        closed = finger_pose(base, turns)
        self.assertEqual(closed, finger_pose(base, turns))
        self.assertEqual(base["Большой"], Quaternion((1, 0, 0), .3))
        a = Pose(Vector(), Quaternion(), base)
        b = Pose(Z, Quaternion(Z, .8), closed)
        mid = interpolate(a, b, .5)
        self.assertAlmostEqual(mid.wrist.z, .5)
        expected = Quaternion((1, 0, 0), .3) @ Quaternion(Z, .3)
        self.assertAlmostEqual(mid.fingers["Большой"].dot(expected), 1, delta=EPS)
        with self.assertRaises(ValueError):
            finger_pose(base, {})
        with self.assertRaises(ValueError):
            interpolate(a, b, 2)
        rig = bpy.context.scene.objects["Запястье"]
        with self.assertRaisesRegex(ValueError, "нет кости"):
            key_pose(rig, Pose(Z, Quaternion(), {"Нет": Quaternion()}), 101)
        # Входные ориентации могут отличаться знаком при переходе через пол-оборота.
        q = rig.rotation_quaternion.copy()
        key_pose(rig, Pose(Z, -q, {}), 101)
        self.assertGreater(rig.rotation_quaternion.dot(q), .999)


def hook_clear(root, hook, parts):
    # В этой пробе дуга ниже кисти, обратная ветвь за пальцами.
    # Разделяющая плоскость может быть разной для каждой грани крюка.
    local = root.matrix_world.inverted()
    corners = [local @ part.matrix_world @ Vector(v) for part in parts for v in part.bound_box]
    left = min(p.x for p in corners)
    bottom = min(p.z for p in corners)
    mesh = hook.to_mesh()
    try:
        points = [local @ hook.matrix_world @ vertex.co for vertex in mesh.vertices]
        if not mesh.polygons or max(v.z for v in points) < .017:
            raise ValueError("Нет обратной ветви на высоте кисти")
        return all(max(points[i].x for i in face.vertices) < left - EPS or
                   max(points[i].z for i in face.vertices) < bottom - EPS
                   for face in mesh.polygons)
    finally:
        hook.to_mesh_clear()


class Umbrella(GripTest):
    def test_straight(self):
        scene = bpy.context.scene
        rig = scene.objects["Запястье"]
        root = scene.objects["Зонт"]
        sign = 1 if sys.argv[-1] == "right" else -1
        supports = {}
        for frame in range(45):
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            parts = {obj.name: obj.evaluated_get(graph) for obj in rig.children}
            center = root.matrix_world.translation
            turn = root.matrix_world.to_quaternion()
            axis = turn @ Z
            wrist = turn.inverted() @ (rig.matrix_world.translation - center)
            if frame == 22:
                self.assertGreater(axis.angle(Z), .24)
                self.assertAlmostEqual(center.z, .09, delta=EPS)
            if frame in (0, 44):
                self.assertAlmostEqual(wrist.x, .221, delta=EPS)
            if 8 <= frame <= 36:
                self.assertLess((wrist - Vector((.091, 0, 0))).length, EPS)
            for obj in (rig, *parts.values()):
                self.assertLess((obj.matrix_world.to_scale() - Vector((1, 1, 1))).length, EPS)
            for label in ("Стержень", "Рукоять", "Верхнее кольцо", "Нижнее кольцо"):
                obj = scene.objects["Зонт." + label].evaluated_get(graph)
                radius = obj.dimensions.x / 2
                z = (obj.matrix_world.translation - center).dot(axis)
                for part in parts.values():
                    level = (part.matrix_world.translation - center).dot(axis)
                    if abs(level - z) > (obj.dimensions.z + part.dimensions.z) / 2:
                        continue
                    gap = clearance(part, center, axis, radius)
                    self.assertGreaterEqual(gap, -EPS, (frame, label, part.name))
                    if not 14 <= frame <= 30 or not part.name.endswith(".опора"):
                        self.assertGreater(gap, EPS, (frame, label, part.name))
            if 14 <= frame <= 30:
                for finger, z in HEIGHTS.items():
                    label = {"Большой": "Верхнее кольцо", "Средний": "Верхнее кольцо",
                             "Мизинец": "Нижнее кольцо"}.get(finger, "Рукоять")
                    surface = scene.objects["Зонт." + label].evaluated_get(graph)
                    radius = .027 if label == "Рукоять" else .030
                    side = -sign if finger == "Большой" else sign
                    target = center + turn @ Vector((0, side * radius, z))
                    self.support(frame, parts[finger + ".опора"], surface, target, supports, frame == 14)

    def test_length(self):
        with self.assertRaisesRegex(ValueError, "прямого участка"):
            shaft_grip((-.03, .03), (-.0345, .0345), 0, (.091, 0))
        with self.assertRaises(ValueError):
            shaft_grip((-.06, .06), (-.0345, .0345), .03, (.091, 0))

    def test_hook(self):
        scene = bpy.context.scene
        root = scene.objects["Зонт"]
        hook = scene.objects["Крюк"]
        rig = scene.objects["Запястье"]
        for frame in range(45):
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            self.assertTrue(hook_clear(root, hook.evaluated_get(graph), rig.children), frame)

        # При монтаже крюка к запястью вместо дальней стороны его конец входит в рукав.
        scene.frame_set(22)
        self.addCleanup(setattr, hook, "rotation_euler", hook.rotation_euler.copy())
        hook.rotation_euler.z = pi
        graph = bpy.context.evaluated_depsgraph_get()
        self.assertFalse(hook_clear(root, hook.evaluated_get(graph), rig.children))
        tip = hook.matrix_world @ hook.data.splines[0].points[-1].co.xyz
        sleeve = scene.objects["Рукав"]
        local = sleeve.matrix_world.inverted() @ tip
        for distance, size in zip(local, sleeve.dimensions):
            self.assertLess(abs(distance), size / 2 - .002)


def bundle_bounds(root, cord):
    # На каждом участке радиус грани ограничен максимумом по её вершинам.
    local = root.matrix_world.inverted() @ cord.matrix_world
    mesh = cord.to_mesh()
    try:
        vertices = [local @ v.co for v in mesh.vertices]
        bounds = set()
        for face in mesh.polygons:
            points = [vertices[i] for i in face.vertices]
            bounds.add((min(v.z for v in points), max(v.z for v in points),
                        max(v.xy.length for v in points)))
        return bounds
    finally:
        cord.to_mesh_clear()


def bundle_gap(part, center, axis, bounds):
    z = (part.matrix_world.translation - center).dot(axis)
    half = part.dimensions.z / 2
    radius = max(r for a, b, r in bounds if a <= z + half and b >= z - half)
    return clearance(part, center, axis, radius)


class Bundle(GripTest):
    def test_motion(self):
        scene = bpy.context.scene
        root = scene.objects["Жгут"]
        sign = 1 if sys.argv[-1] == "right" else -1
        supports = {}
        for frame in range(45):
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            cord = scene.objects["Шнур"].evaluated_get(graph)
            bounds = bundle_bounds(root, cord)
            center = root.matrix_world.translation
            turn = root.matrix_world.to_quaternion()
            axis = turn @ Z
            if frame == 22:
                self.assertAlmostEqual(center.z, .06, delta=EPS)
                self.assertGreater(axis.angle(Z), .29)
            for suffix, level, start, end, radii in (
                    ("", -.045, 0, 24, (.032, .030, .032, .027, .024)),
                    (".001", .045, 20, 44, (.032, .027, .032, .024, .030))):
                rig = scene.objects["Запястье" + suffix]
                parts = {obj.name: obj.evaluated_get(graph) for obj in rig.children}
                self.assertEqual(len(parts), 12)
                for obj in (rig, *parts.values()):
                    self.assertLess((obj.matrix_world.to_scale() - Vector((1, 1, 1))).length, EPS)
                wrist = turn.inverted() @ (rig.matrix_world.translation - center)
                phase = 44 - frame if suffix else frame
                if phase <= 30 or phase >= 40:
                    x = .094 if phase <= 30 else .224
                    self.assertLess((wrist - Vector((-x if suffix else x, 0, level))).length, EPS)
                holding = start <= frame <= end
                for part in parts.values():
                    z = (part.matrix_world.translation - center).dot(axis)
                    half = part.dimensions.z / 2
                    # Обе руки вместе с рукавами остаются по разные стороны середины.
                    self.assertGreater(z if suffix else -z, half)
                    gap = bundle_gap(part, center, axis, bounds)
                    self.assertGreaterEqual(gap, -EPS, (frame, part.name))
                    if not holding or ".опора" not in part.name:
                        self.assertGreater(gap, EPS, (frame, part.name))
                if holding:
                    for (finger, z), radius in zip(HEIGHTS.items(), radii):
                        # Принимающая кисть зеркальна и развёрнута на пол-оборота.
                        side = -sign if finger == "Большой" else sign
                        if finger == "Большой":
                            z = HEIGHTS["Средний"]
                        target = center + turn @ Vector((0, side * radius, level + z))
                        pad = parts[finger + ".опора" + suffix]
                        self.support(frame, pad, cord, target, supports, frame == start)

    def test_late_grip(self):
        scene = bpy.context.scene
        receiving = scene.objects["Запястье.001"]
        scene.frame_set(19)
        early = {b.name: b.rotation_quaternion.copy() for b in receiving.pose.bones}
        # На первом кадре отпускания вторая рука ещё не успела сомкнуться.
        scene.frame_set(25)
        self.addCleanup(scene.frame_set, 25)
        for bone in receiving.pose.bones:
            bone.rotation_quaternion = early[bone.name]
        graph = bpy.context.evaluated_depsgraph_get()
        root = scene.objects["Жгут"]
        bounds = bundle_bounds(root, scene.objects["Шнур"].evaluated_get(graph))
        center = root.matrix_world.translation
        axis = root.matrix_world.to_quaternion() @ Z
        for rig in (scene.objects["Запястье"], receiving):
            for part in rig.children:
                self.assertGreater(bundle_gap(part.evaluated_get(graph), center, axis, bounds), EPS)

    def test_profile(self):
        scene = bpy.context.scene
        scene.frame_set(22)
        curve = scene.objects["Шнур"].data
        points = curve.splines[0].points
        old = [p.radius for p in points]
        self.addCleanup(points.foreach_set, "radius", old)
        shape_bundle(curve, [v * curve.bevel_depth for v in old])
        for bad in (old[:-1], old + [1], old[:-1] + [0], old[:-1] + [float("nan")]):
            with self.assertRaises(ValueError):
                shape_bundle(curve, bad)
            for point, expected in zip(points, old):
                self.assertAlmostEqual(point.radius, expected, delta=EPS)
        # Постоянная толщина одновременно даёт просвет у большого и заход в мизинец.
        shape_bundle(curve, [.030] * len(points))
        graph = bpy.context.evaluated_depsgraph_get()
        cord = scene.objects["Шнур"].evaluated_get(graph)
        root = scene.objects["Жгут"]
        center = root.matrix_world.translation
        axis = root.matrix_world.to_quaternion() @ Z
        bounds = bundle_bounds(root, cord)
        for name, expected in (("Большой", .002), ("Мизинец", -.006)):
            gap = bundle_gap(scene.objects[name + ".опора"], center, axis, bounds)
            self.assertAlmostEqual(gap, expected, delta=EPS)
        # Отрицательной оценки по габаритам недостаточно. Вершина шнура внутри
        # прямой части фаланги, с запасом на скругление краёв.
        sign = 1 if sys.argv[-1] == "right" else -1
        point = root.matrix_world @ Vector((0, sign * .030, -.072))
        self.assertTrue(on_surface(cord, point))
        pad = scene.objects["Мизинец.опора"]
        for coord, size in zip(pad.matrix_world.inverted() @ point, pad.dimensions):
            self.assertLess(abs(coord), size / 2 - .002)


def disk_on_palm(palm, disk, sign):
    # Две независимые координаты плоскости и высота дна над её поверхностью.
    local = palm.matrix_world.inverted() @ disk.matrix_world
    x, y, z = local.translation
    gap = sign * y - (palm.dimensions.y + disk.dimensions.z) / 2
    return Vector((x, -sign * z, gap))


def separated(first, second):
    # Достаточное условие разделения горизонтальных дисков, в том числе при переносе.
    delta = first.matrix_world.translation - second.matrix_world.translation
    sizes = first.dimensions + second.dimensions
    return delta.xy.length > sizes.x / 2 or abs(delta.z) > sizes.z / 2


def rim_offset(palm, disk):
    # Поворот относительно ладони виден по точке на ободе даже при неподвижном центре.
    local = palm.matrix_world.inverted() @ disk.matrix_world
    return local.to_3x3() @ Vector((disk.dimensions.x / 2, 0, 0))


class Coins(unittest.TestCase):
    def test_motion(self):
        scene = bpy.context.scene
        sign = 1 if sys.argv[-1] == "right" else -1
        rig = scene.objects["Запястье"]
        for frame in range(49):
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            palm = scene.objects["Ладонь"].evaluated_get(graph)
            for obj in (rig, *rig.children):
                self.assertLess((obj.matrix_world.to_scale() - Vector((1, 1, 1))).length, EPS)
            normal = palm.matrix_world.to_quaternion() @ Vector((0, sign, 0))
            self.assertLess((normal - Z).length, EPS)
            if frame in (0, 34, 48):
                self.assertAlmostEqual(palm.matrix_world.to_euler().z, sign * .7 if frame == 48 else 0,
                                       delta=EPS)
            disks = []
            for name, radius, depth, seat, holding in (
                    ("Оплата", .016, .003, 0, frame <= 8),
                    ("Сдача 1", .011, .002, -.014, frame >= 32),
                    ("Сдача 2", .012, .0024, .014, frame >= 34)):
                disk = scene.objects[name + ".Диск"].evaluated_get(graph)
                center = disk.matrix_world.translation
                self.assertLess((disk.dimensions - Vector((2 * radius, 2 * radius, depth))).length, EPS)
                self.assertLess((disk.matrix_world.to_quaternion() @ Z - Z).length, EPS)
                for other in disks:
                    self.assertTrue(separated(disk, other), (frame, name, other.name))
                disks.append(disk)
                for part in rig.children:
                    if part.name == "Ладонь":
                        continue
                    # Проекции габаритов детали на вертикаль и на направление
                    # к центру диска. Достаточно разделения по одной оси.
                    corners = [part.matrix_world @ Vector(v) - center for v in part.bound_box]
                    axis = (part.matrix_world.translation - center).xy.normalized()
                    self.assertTrue(max(v.z for v in corners) < -depth / 2 or
                                    min(v.xy.dot(axis) for v in corners) > radius, (frame, name, part.name))
                pos = disk_on_palm(palm, disk, sign)
                if not holding:
                    self.assertGreater(pos.z, EPS, (frame, name))
                    continue
                self.assertLess((pos - Vector((0, seat, 0))).length, EPS, (frame, name))
                self.assertLess((rim_offset(palm, disk) - Vector((radius, 0, 0))).length, EPS)
                for v in disk.data.vertices:
                    if v.co.z < 0:
                        self.assertTrue(on_surface(palm, disk.matrix_world @ v.co), (frame, name))

    def test_faults(self):
        scene = bpy.context.scene
        scene.frame_set(48)
        palm = scene.objects["Ладонь"]
        disk = scene.objects["Сдача 1.Диск"]
        sign = 1 if sys.argv[-1] == "right" else -1
        old = disk.location.copy()
        self.addCleanup(setattr, disk, "location", old)
        for delta in (-.001, .001):
            disk.location.z = old.z + delta
            bpy.context.view_layer.update()
            self.assertAlmostEqual(disk_on_palm(palm, disk, sign).z, delta, delta=EPS)
        disk.location = old + Vector((.002, 0, 0))
        bpy.context.view_layer.update()
        pos = disk_on_palm(palm, disk, sign)
        self.assertAlmostEqual(pos.z, 0, delta=EPS)
        self.assertAlmostEqual(pos.x, .002, delta=EPS)
        self.assertTrue(on_surface(palm, disk.matrix_world.translation - Z * .001))

        disk.location = old
        self.addCleanup(setattr, disk, "rotation_euler", disk.rotation_euler.copy())
        disk.rotation_euler.z = .3
        bpy.context.view_layer.update()
        self.assertLess((disk_on_palm(palm, disk, sign) - Vector((0, -.014, 0))).length, EPS)
        self.assertGreater(rim_offset(palm, disk).yz.length, .003)

    def test_crossing(self):
        scene = bpy.context.scene
        scene.frame_set(33)
        first = scene.objects["Сдача 1.Диск"]
        second = scene.objects["Сдача 2.Диск"]
        self.assertTrue(separated(first, second))
        # Промежуточное смещение в сторону первой монеты при опускании второй.
        self.addCleanup(setattr, second, "location", second.location.copy())
        second.location.y -= .008
        second.location.z -= .003
        bpy.context.view_layer.update()
        self.assertFalse(separated(first, second))
        # Точка на ободе второй монеты строго внутри вписанного цилиндра первой.
        point = second.matrix_world @ Vector((0, -.012, -.0012))
        self.assertTrue(on_surface(second, point))
        local = first.matrix_world.inverted() @ point
        self.assertLess(local.xy.length, .010)
        self.assertLess(abs(local.z), .001)

    def test_layout(self):
        for disks in ([(.015, 0, .011, .002)], [(0, 0, .01, .002), (0, .015, .01, .002)],
                      [(0, 0, .011, 0)], [(0, 0, float("nan"), .002)]):
            with self.assertRaises(ValueError):
                coin_seats((.020, .030), disks)


if sys.argv[-1] not in ("right", "left"):
    raise ValueError("Последним аргументом укажите сторону right или left")
options = sys.argv[sys.argv.index("--") + 1:]
case = Example
if "--coins" in options:
    case = Coins
elif "--bundle" in options:
    case = Bundle
elif "--umbrella" in options:
    case = Umbrella
suite = unittest.defaultTestLoader.loadTestsFromTestCase(case)
if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
    raise RuntimeError("Проверка хвата не пройдена")
