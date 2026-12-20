"""Хват для свободного скелета с началом в запястье и локальными поворотами костей."""
from dataclasses import dataclass
from math import hypot, isfinite

from mathutils import Quaternion, Vector


@dataclass
class Pose:
    wrist: Vector
    rotation: Quaternion
    fingers: dict[str, Quaternion]


def finger_pose(neutral, turns):
    """Повороты в локальных осях костей относительно одной исходной позы."""
    if neutral.keys() != turns.keys():
        raise ValueError("Для каждой управляемой кости нужен поворот, в том числе единичный")
    return {name: neutral[name] @ delta for name, delta in turns.items()}


def at_axis(matrix, azimuth, offset, fingers, orientation=None):
    """Смещение от оси в BU. Матрица предмета без сдвига осей и отражения."""
    turn = matrix.to_quaternion() @ Quaternion((0, 0, 1), azimuth)
    # Масштаб предмета уже учтён при подборе опор и смещения.
    return Pose(matrix.translation + turn @ Vector(offset),
                turn @ (orientation if orientation is not None else Quaternion()), fingers)


# Сохраняем имя для сценариев со стаканом.
at_cup = at_axis


def shaft_grip(straight, span, center, wrist_xy):
    """Смещение до поворота. Участок задан от начала оси, охват относительно запястья, всё в BU."""
    low, high = straight
    bottom, top = span
    if not (low <= center + bottom < center + top <= high):
        raise ValueError("Хват выходит за границы прямого участка")
    x, y = wrist_xy
    return Vector((x, y, center))


def coin_seats(half_size, disks):
    """Центры дисков (x, y, радиус, толщина) над прямоугольной опорой XY в BU."""
    half_x, half_y = half_size
    if not all(isfinite(v) and v > 0 for v in (half_x, half_y)):
        raise ValueError("Нужны положительные полуразмеры плоской опоры")
    centers = []
    for i, (x, y, radius, thickness) in enumerate(disks):
        if not all(isfinite(v) for v in (x, y, radius, thickness)) or radius <= 0 or thickness <= 0:
            raise ValueError("Проверьте координаты, радиус и толщину монеты")
        if abs(x) + radius > half_x or abs(y) + radius > half_y:
            raise ValueError("Монета выходит за плоскую часть ладони")
        for u, v, other, _ in disks[:i]:
            if hypot(x - u, y - v) < radius + other:
                raise ValueError("Монеты перекрываются")
        centers.append(Vector((x, y, thickness / 2)))
    return centers


def shape_bundle(curve, radii):
    """Радиусы в локальных BU для каждой точки одной ломаной с круглым сечением."""
    if (len(curve.splines) != 1 or curve.splines[0].type != 'POLY'
            or curve.bevel_mode != 'ROUND' or curve.bevel_depth <= 0):
        raise ValueError("Нужна одна POLY с круглым сечением и положительным bevel_depth")
    points = curve.splines[0].points
    if len(radii) != len(points) or not all(isfinite(r) and r > 0 for r in radii):
        raise ValueError("Для каждой точки нужен конечный положительный радиус")
    # Blender хранит множитель базовой толщины. Повторный расчёт не накапливает его.
    for point, radius in zip(points, radii):
        point.radius = radius / curve.bevel_depth


def interpolate(start, end, amount):
    if not 0 <= amount <= 1 or start.fingers.keys() != end.fingers.keys():
        raise ValueError("Нужны доля от 0 до 1 и одинаковый набор костей")
    return Pose(start.wrist.lerp(end.wrist, amount),
                start.rotation.slerp(end.rotation, amount),
                {name: value.slerp(end.fingers[name], amount) for name, value in start.fingers.items()})


def key_pose(rig, pose, frame):
    """Ключи по возрастанию кадров для скелета без родителя и ограничений."""
    if rig.parent or rig.type != 'ARMATURE':
        raise ValueError("Ожидается свободный скелет с началом в запястье")
    rotations = [(rig, pose.rotation)]
    for name, value in pose.fingers.items():
        bone = rig.pose.bones.get(name)
        if bone is None:
            raise ValueError(f"В скелете нет кости {name}")
        rotations.append((bone, value))
    if any(obj.rotation_mode != 'QUATERNION' for obj, _ in rotations):
        raise ValueError("Задайте режим QUATERNION для скелета и управляемых костей")
    rig.location = pose.wrist
    rig.keyframe_insert(data_path="location", frame=frame)
    for obj, value in rotations:
        # q и −q задают одну ориентацию, но противоположные ключи проходят через ноль.
        obj.rotation_quaternion = -value if obj.rotation_quaternion.dot(value) < 0 else value
        obj.keyframe_insert(data_path="rotation_quaternion", frame=frame)
