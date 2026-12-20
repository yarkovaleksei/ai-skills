"""Настройка новой двухзвенной цепи в Blender. Углы в радианах."""
from math import pi

from mathutils import Quaternion


def setup_limb(upper, lower, tip, target, pole, *, axis, base_range, flex, pole_angle):
    """Два шарнира с общей локальной осью и жёсткий конец с ориентацией цели.

    Передайте три PoseBone в покое и два независимых объекта. Знак flex
    выбирает разрешённое направление сгиба относительно прямой цепи.
    """
    if (lower.parent != upper or tip.parent != lower or not lower.bone.use_connect
            or not tip.bone.use_connect):
        raise ValueError("Нужны три последовательные соединённые кости")
    rig = upper.id_data
    if (rig.animation_data or any(b.constraints or not b.matrix_basis.is_identity
                                  for b in (upper, lower, tip))):
        raise ValueError("Нужна новая цепь без позы, ограничений и анимации")
    if target == pole or any(obj is None or obj == rig for obj in (target, pole)):
        raise ValueError("Нужны отдельные цель и ориентир")
    lo, hi = base_range
    if (axis not in ('X', 'Z') or not -pi <= lo < hi <= pi or not lo <= 0 <= hi
            or not 0 < abs(flex) < pi or not -pi <= pole_angle <= pi):
        raise ValueError("Проверьте ось X/Z и пределы поворота в радианах")
    delta = upper.bone.matrix_local.to_3x3() - lower.bone.matrix_local.to_3x3()
    if max(row.length for row in delta) > 1e-5:
        raise ValueError("В покое оба звена должны иметь одинаковые оси")

    for bone, limits in ((upper, base_range), (lower, sorted((0, flex)))):
        for coordinate in 'xyz':
            enabled = coordinate == axis.lower()
            setattr(bone, 'lock_ik_' + coordinate, not enabled)
            setattr(bone, 'use_ik_limit_' + coordinate, enabled)
            if enabled:
                setattr(bone, 'ik_min_' + coordinate, limits[0])
                setattr(bone, 'ik_max_' + coordinate, limits[1])
        bone.ik_stretch = 0

    # Прямая стартовая поза вырождена. Задаём лишь начальный сгиб для решателя.
    lower.rotation_mode = 'QUATERNION'
    lower.rotation_quaternion = Quaternion((1, 0, 0) if axis == 'X' else (0, 0, 1), flex / 4)
    ik = lower.constraints.new('IK')
    ik.chain_count = 2
    ik.use_stretch = False
    ik.target = target
    ik.pole_target = pole
    ik.pole_angle = pole_angle
    # Начало конечной детали следует за решением IK даже при недолёте до цели.
    tip.constraints.new('COPY_ROTATION').target = target
