"""Два учебных скелета с независимыми целями и ориентирами сгиба."""
import argparse
from dataclasses import dataclass
from math import pi, radians
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from limb_ik import setup_limb


@dataclass(frozen=True)
class Limb:
    role: str
    parent: str
    span: float
    lengths: tuple[float, float, float]
    axis: str
    flex: int
    base: int
    support: bool = True

    @property
    def offset(self):
        # Середина переднего нижнего ребра жёсткой детали.
        return Vector((0, self.lengths[2], -.05))


# Концы костей в пространстве скелета, от корня к голове.
BODY = {
    "biped": dict(root=(0, 0, .86), pelvis=(0, 0, 1.05), spine=(0, 0, 1.54),
                  chest=(0, 0, 1.79), head=(0, 0, 2.08)),
    "quadruped": dict(root=(0, .65, .71), pelvis=(0, .65, .90), spine=(0, -.38, .96),
                      chest=(0, -.65, .98), head=(0, -1.02, 1.24)),
}
LIMBS = {
    "biped": (Limb("arm", "chest", .37, (.46, .38, .17), 'X', -110, 100, False),
              Limb("leg", "pelvis", .18, (.60, .52, .26), 'X', 105, 85)),
    "quadruped": (Limb("front", "chest", .21, (.49, .55, .18), 'Z', -95, 90),
                   Limb("hind", "pelvis", .24, (.59, .40, .21), 'X', 115, 80)),
}


def branches(model):
    for limb in LIMBS[model]:
        for side, sign in (('L', 1), ('R', -1)):
            start = Vector(BODY[model][limb.parent]) + Vector((sign * limb.span, 0, 0))
            yield limb, limb.role + '.' + side, start


def skeleton(model):
    data = bpy.data.armatures.new(model)
    rig = bpy.data.objects.new(model, data)
    bpy.context.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.show_in_front = True
    data.display_type = 'STICK'
    bpy.ops.object.mode_set(mode='EDIT')

    def add(name, parent, tail, roll=None):
        bone = data.edit_bones.new(name)
        if parent:
            bone.parent = parent
            bone.head = parent.tail
            bone.use_connect = True
        bone.tail = tail
        if roll:
            bone.align_roll(Vector(roll))
        return bone

    parent = None
    for role, end in BODY[model].items():
        parent = add(role, parent, end)
    for limb, name, start in branches(model):
        anchor = add(name + ".mount", data.edit_bones[limb.parent], start)
        a, b, length = limb.lengths
        # В обеих раскладках ось шарнира направлена по +X скелета.
        roll = (0, 1, 0) if limb.axis == 'X' else (1, 0, 0)
        first = add(name + ".upper", anchor, start - Vector((0, 0, a)), roll)
        second = add(name + ".lower", first, start - Vector((0, 0, a + b)), roll)
        add(name + ".tip", second, second.tail - Vector((0, length, 0)), (0, 0, 1))
    bpy.ops.object.mode_set(mode='OBJECT')
    return rig


def control(name, position):
    obj = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(obj)
    obj.empty_display_type = 'ARROWS'
    obj.empty_display_size = .14
    obj.location = position
    return obj


def build(model):
    rig = skeleton(model)
    if model == "quadruped":
        rig.location = (.4, -.2, 0)
        rig.rotation_euler.z = .6
    bpy.context.view_layer.update()
    world = rig.matrix_world
    for limb, name, start in branches(model):
        height = .05 if limb.support else start.z - .85 * sum(limb.lengths[:2])
        target = control(name + ".goal", world @ Vector((start.x, start.y, height)))
        target.rotation_euler = (world @ Matrix.Rotation(pi, 4, 'Z')).to_euler()
        side = -1 if limb.flex > 0 else 1
        pole = control(name + ".pole", world @ (start + Vector((0, side, -.3))))
        angle = side * pi / 2 if limb.axis == 'X' else (pi if side > 0 else 0)
        setup_limb(*(rig.pose.bones[name + suffix] for suffix in (".upper", ".lower", ".tip")),
                   target, pole, axis=limb.axis, base_range=(-radians(limb.base), radians(limb.base)),
                   flex=radians(limb.flex), pole_angle=angle)

    material = bpy.data.materials.new("Оболочка")
    material.diffuse_color = (.12, .45, .68, 1)
    for bone in rig.data.bones:
        if bone.name == "root":
            continue
        bpy.ops.mesh.primitive_cube_add(size=1)
        obj = bpy.context.object
        obj.name = bone.name
        obj.parent, obj.parent_type, obj.parent_bone = rig, 'BONE', bone.name
        obj.location = (0, -bone.length / 2, 0)
        width = .20 if bone.name in BODY[model] else .10
        obj.scale = (width, bone.length, width)
        obj.data.materials.append(material)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=BODY)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if not bpy.app.background or bpy.data.filepath:
        parser.error("Нужен отдельный фоновый Blender без открытого файла")
    path = args.output.absolute()
    if path.suffix != ".blend" or path.exists() or path.is_symlink() or not path.parent.is_dir():
        parser.error("Нужен новый файл .blend в существующем каталоге")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build(args.model)
    bpy.ops.wm.save_as_mainfile(filepath=str(path), check_existing=True)
