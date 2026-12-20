"""Проверка только учебных моделей. Все варианты сохраняются во временный каталог."""
from math import acos, atan2, copysign, cos, pi, radians, sin, sqrt
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Matrix, Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from demo import BODY, branches


def close(error, limit, label):
    if not abs(error) <= limit:
        raise AssertionError(f"{label}: {error} вне допуска {limit}")


def matrix_error(a, b):
    return max(row.length for row in a - b)


def distance(a, b, angle):
    return sqrt(a*a + b*b + 2 * a * b * cos(angle))


def cases(limb):
    a, b, _ = limb.lengths
    bound = distance(a, b, radians(limb.flex))
    assert abs(a - b) < bound - .16 < bound < .8 * (a + b) < a + b
    # Радиус, наклон луча от вертикали, теоретический недолёт.
    yield "reach", .8*(a+b), .36, 0
    yield "boundary", bound, 0, 0
    yield "length", a+b+.20, .88, .20
    yield "limit", bound-.16, 0, .16


def check_limb(rig, limb, name, start, target, miss):
    upper, lower, tip = (rig.pose.bones[name + s] for s in (".upper", ".lower", ".tip"))
    a, b, _ = limb.lengths
    close((upper.head - start).length, 1e-5, name + " начало")
    for bone, size in zip((upper, lower, tip), limb.lengths):
        close(bone.vector.length - size, 1e-5, name + " длина")
        close((bone.matrix.to_scale() - Vector((1, 1, 1))).length, 1e-5, name + " масштаб")
    ik, = lower.constraints
    assert ik.type == 'IK' and ik.enabled and ik.is_valid and ik.influence == 1
    assert ik.chain_count == 2 and not ik.use_stretch
    assert ik.target.name == name + ".goal" and ik.pole_target.name == name + ".pole"
    base = radians(limb.base)
    flex = radians(limb.flex)
    for bone, limits in ((upper, (-base, base)), (lower, sorted((0, flex)))):
        assert bone.ik_stretch == 0
        for axis in 'xyz':
            free = axis == limb.axis.lower()
            assert getattr(bone, 'lock_ik_' + axis) != free
            assert getattr(bone, 'use_ik_limit_' + axis) == free, name + " предел"
            if free:
                for key, value in zip(('ik_min_', 'ik_max_'), limits):
                    close(getattr(bone, key + axis) - value, 1e-6, name + " предел")

    # Независимая плоская геометрия. Угол между векторами звеньев равен
    # нулю при разгибании. Для недостижимой цели берём ближайший радиус.
    ray = rig.matrix_world.inverted() @ target.translation - start
    radius = min(a + b, max(ray.length, distance(a, b, flex)))
    close(abs(ray.length - radius) - miss, 1e-6, name + " расчётный недолёт")
    cosine = (radius**2 - a*a - b*b) / (2 * a * b)
    bend = copysign(acos(max(-1, min(1, cosine))), flex)
    direction = atan2(ray.y, -ray.z)
    swing = direction - atan2(b*sin(bend), a+b*cos(bend))
    assert abs(swing) < base and abs(bend) <= abs(flex) + 1e-5
    u, v = upper.vector, lower.vector
    actual = atan2(u.cross(v).x, u.dot(v))
    angle = atan2(u.y, -u.z)
    # При полном разгибании сторона не определена.
    if abs(bend) > .01:
        assert ray.cross(u).x * flex < 0, name + " сторона"
    assert abs(angle) <= base + 1e-5 and -1e-5 <= actual*copysign(1, flex) <= abs(flex)+1e-5
    tolerance = .007 if ray.length > a + b else .001
    close(actual - bend, tolerance, name + " сгиб")
    close(angle - swing, tolerance, name + " основание")
    for bone, rotation in ((upper, swing), (lower, swing + bend)):
        expected = Matrix.Rotation(rotation, 3, 'X') @ bone.bone.matrix_local.to_3x3()
        close(matrix_error(bone.matrix.to_3x3(), expected), tolerance, name + " ориентация")
    joint = start + Vector((0, a*sin(swing), -a*cos(swing)))
    close((lower.head - joint).length, a*tolerance, name + " сустав")
    end = rig.matrix_world @ tip.matrix
    close(matrix_error(end.to_3x3(), target.to_3x3()), 1e-5, name + " поворот конца")
    error = (end.translation - target.translation).length
    close(error - miss, .0002, name + " цель")
    # Обе точки опоры берём с нижних рёбер сетки после привязки.
    mesh = bpy.data.objects[name + ".tip"]
    for y, offset in ((-.5, Vector((0, 0, -.05))), (.5, limb.offset)):
        edge = [mesh.matrix_world @ v.co for v in mesh.data.vertices
                if v.co.y == y and v.co.z == -.5]
        assert len(edge) == 2
        point = (edge[0] + edge[1]) / 2
        close((point - end @ offset).length, 1e-5, name + " крепление")
        close((point - target @ offset).length - miss, .0002, name + " рабочая точка")
    return error, actual, abs(bend - actual)


def supports(model):
    return {name: bpy.data.objects[name + ".tip"].matrix_world.copy()
            for limb, name, _ in branches(model) if limb.support}


def verify(model, goals, fixed, active=None, miss=0):
    bpy.context.view_layer.update()
    rig, = (o for o in bpy.context.scene.objects if o.type == 'ARMATURE')
    rig = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    assert rig.name == model and not rig.animation_data
    world = Matrix.Identity(4)
    if model == "quadruped":
        world = Matrix.Translation((.4, -.2, 0)) @ Matrix.Rotation(.6, 4, 'Z')
    close(matrix_error(rig.matrix_world, world), 1e-6, "скелет")
    parent = None
    for role, tail in BODY[model].items():
        bone = rig.pose.bones[role]
        assert bone.parent == parent
        close((bone.tail - Vector(tail)).length, 1e-5, role)
        close(matrix_error(bone.matrix, bone.bone.matrix_local), 1e-5, role)
        parent = bone
    for bone in rig.pose.bones:
        if bone.name != 'root':
            assert bone.parent and bone.bone.use_connect
            close((bone.head - bone.parent.tail).length, 1e-5, bone.name + " связь")
    drift = 0
    for limb, name, start in branches(model):
        parent = rig.pose.bones[limb.parent]
        for part in (".mount", ".upper", ".lower", ".tip"):
            bone = rig.pose.bones[name + part]
            assert bone.parent == parent
            parent = bone
        result = check_limb(rig, limb, name, start, goals[name], miss if name == active else 0)
        if name == active:
            print(f"{model} {name} ошибка={result[0]:.8f} BU сгиб={result[1]:.7f} рад "
                  f"отклонение={result[2]:.7f} рад")
        elif limb.support:
            foot = bpy.data.objects[name + ".tip"].matrix_world
            close(matrix_error(foot, fixed[name]), 1e-5, name + " опора")
            for y in (-.5, .5):
                offset = Vector((0, y, -.5))
                close((foot @ offset).z, .0002, name + " пол")
                drift = max(drift, (foot @ offset - fixed[name] @ offset).length)
    return drift


def defects(source, model, goals, fixed):
    # Переворот может оставить цель достигнутой. Сдвиг вдоль пола сохраняет высоту.
    name = next(iter(fixed))
    for label in ("сторона", "предел", "опора", "поворот конца", "крепление", "скелет"):
        bpy.ops.wm.open_mainfile(filepath=str(source), use_scripts=False)
        rig = bpy.data.objects[model]
        lower = rig.pose.bones[name + ".lower"]
        goal = bpy.data.objects[name + ".goal"]
        expected = goals.copy()
        if label == "сторона":
            ik = lower.constraints[0]
            ik.pole_angle += pi if ik.pole_angle <= 0 else -pi
            bpy.context.view_layer.update()
            close((rig.matrix_world @ lower.tail - goal.location).length, .0002, "цель при перевороте")
        elif label == "предел":
            lower.use_ik_limit_x = lower.use_ik_limit_z = False
        elif label == "опора":
            goal.location += rig.matrix_world.to_3x3() @ Vector((0, .01, 0))
            bpy.context.view_layer.update()
            expected[name] = goal.matrix_world.copy()
        elif label == "поворот конца":
            goal.rotation_euler.z += .2
        elif label == "крепление":
            bpy.data.objects[name + ".tip"].location.y += .005
        else:
            rig.location.x += .01
        try:
            verify(model, expected, fixed)
        except AssertionError as error:
            if label not in str(error):
                raise
        else:
            raise AssertionError("Пропущена ошибка: " + label)


def suite(model, directory):
    goals = {name: bpy.data.objects[name + ".goal"].matrix_world.copy()
             for _, name, _ in branches(model)}
    fixed = supports(model)
    verify(model, goals, fixed)
    drift = 0
    # Посторонний объект разделяет материал с моделью.
    obj = bpy.data.objects.new("Образец", bpy.data.meshes.new("Образец"))
    bpy.context.collection.objects.link(obj)
    obj.location = (3, 4, 5)
    obj.data.materials.append(bpy.data.materials["Оболочка"])
    color = tuple(obj.data.materials[0].diffuse_color)
    source = directory / "Исходник.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(source))
    original = source.read_bytes()
    for limb, name, start in branches(model):
        if not name.endswith('.L'):
            continue
        for case, radius, angle, miss in cases(limb):
            bpy.ops.wm.open_mainfile(filepath=str(source), use_scripts=False)
            rig = bpy.data.objects[model]
            goal = bpy.data.objects[name + ".goal"]
            position = start + Vector((0, radius*sin(angle), -radius*cos(angle)))
            target = goals[name] @ Matrix.Rotation(.23, 4, 'Z')
            target.translation = rig.matrix_world @ position
            goal.matrix_world = target
            path = directory / f"{name}-{case}.blend"
            bpy.ops.wm.save_as_mainfile(filepath=str(path))
            bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
            print(case, end=" ")
            drift = max(drift, verify(model, {**goals, name: target}, fixed, name, miss))
            sample = bpy.data.objects["Образец"]
            assert tuple(sample.location) == (3, 4, 5)
            assert sample.data.materials[0] == bpy.data.objects[name + ".tip"].data.materials[0]
            assert tuple(sample.data.materials[0].diffuse_color) == color
    print(f"Максимальный сдвиг опор {drift:.9f} BU")
    defects(source, model, goals, fixed)
    assert source.read_bytes() == original


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        suite(sys.argv[-1], Path(folder))
