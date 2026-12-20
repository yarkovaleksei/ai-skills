"""Сравнение удержания цели и длин звеньев на учебном скелете и Rigify."""
from math import degrees, radians
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import addon_utils
import bpy
from mathutils import Quaternion, Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/blender-character/scripts"))
from demo import build


def create(human):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if not human:
        build("biped")
        return

    # Параметры дополнения нужны генератору только в этом процессе.
    if not addon_utils.enable("rigify", default_set=True):
        raise RuntimeError("Для пробы нужен Rigify")
    bpy.ops.object.armature_human_metarig_add()
    bpy.ops.pose.rigify_generate()
    rig = bpy.data.objects["rig"]
    for side in ("L", "R"):
        for role in ("upper_arm_parent", "thigh_parent"):
            control = rig.pose.bones[f"{role}.{side}"]
            if control["IK_FK"] != 0 or control["IK_parent"] != 1 or control["pole_vector"]:
                raise RuntimeError("Изменились исходные настройки Rigify, сверьте карту ролей")
            control["IK_Stretch"] = 0.0
    rig.update_tag()
    bpy.context.view_layer.update()


def animate(human):
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, 41
    if human:
        bones = bpy.data.objects["rig"].pose.bones
        body, hand = bones["chest"], bones["hand_ik.L"]
        start = hand.matrix.copy()
        # У обеих учебных моделей пространство скелета совпадает с мировым.
        forward = start.to_3x3() @ Vector((0, 1, 0))
        end = forward.rotation_difference(Vector((0, -1, 0))).to_matrix().to_4x4() @ start
        end.translation = (.335, -.320, 1.270)
        target = end @ Vector((0, bones["DEF-hand.L"].bone.length, 0))
    else:
        body = bpy.data.objects["biped"].pose.bones["spine"]
        hand = bpy.data.objects["arm.L.goal"]
        start = hand.matrix_world.copy()
        end = start.copy()
        end.translation = (.37, -.425, 1.19)
        target = Vector((.37, -.595, 1.19))

    for frame, angle in ((1, 0), (13, 9), (21, 15), (29, 9), (41, 0)):
        scene.frame_set(frame)
        body.rotation_quaternion = Quaternion((1, 0, 0), radians(angle))
        body.keyframe_insert("rotation_quaternion")
        bpy.context.view_layer.update()
        pose = end if angle else start
        if human:
            hand.matrix = pose
            hand.keyframe_insert("rotation_quaternion")
        else:
            hand.location = pose.translation
        hand.keyframe_insert("location")
    scene.frame_set(1)
    return target


def landmarks(rig, graph, human):
    if human:
        p = rig.pose.bones
        feet = [rig.matrix_world @ v for side in ("L", "R")
                for v in (p["ORG-heel.02." + side].head, p["DEF-toe." + side].tail,
                          p["DEF-foot." + side].head)]
        return rig.matrix_world @ p["DEF-hand.L"].tail, feet

    def point(name, y, z):
        obj = bpy.data.objects[name].evaluated_get(graph)
        return obj.matrix_world @ Vector((0, y, z))

    return point("arm.L.tip", .5, 0), [
        point("leg." + side + ".tip", y, -.5) for side in ("L", "R") for y in (-.5, .5)]


def measure(path, human, target):
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
    rig = bpy.data.objects["rig" if human else "biped"]
    chains = ([("ORG-upper_arm.L", "ORG-forearm.L"), ("ORG-thigh.L", "ORG-shin.L"),
               ("ORG-thigh.R", "ORG-shin.R")] if human else
              [(key + ".upper", key + ".lower") for key in ("arm.L", "leg.L", "leg.R")])
    inputs, hands, shoulders, feet, bends, normals, lengths = [], {}, {}, {}, [], [], []
    for i in range(81):
        frame = 1 + i / 2
        bpy.context.scene.frame_set(int(frame), subframe=frame % 1)
        graph = bpy.context.evaluated_depsgraph_get()
        obj = rig.evaluated_get(graph)
        p = obj.pose.bones
        if human:
            for name in ("hand_ik.L", "chest", "torso", "foot_ik.L", "foot_ik.R"):
                inputs.extend(x for row in p[name].matrix_basis for x in row)
        hands[frame], feet[frame] = landmarks(obj, graph, human)
        shoulders[frame] = obj.matrix_world @ p[chains[0][0]].head
        a, b = chains[0]
        bends.append(degrees(p[a].vector.angle(p[b].vector)))
        normals.append([p[a].vector.cross(p[b].vector).normalized() for a, b in chains])
        for chain in chains:
            for name in chain:
                bone = p[name]
                delta = bone.vector.length - bone.bone.length
                lengths.append((abs(delta), frame, name, 100 * delta / bone.bone.length))

    if rig.animation_data and any(not d.is_valid for d in rig.animation_data.drivers):
        raise RuntimeError(f"Недействительный драйвер в {path.stem}")
    gap = {f: (v - target).length for f, v in hands.items()}
    contact = max(((d, f) for f, d in gap.items() if 13 <= f <= 29), key=lambda pair: pair[0])
    drift = max((v - ref).length for row in feet.values() for v, ref in zip(row, feet[1]))
    back = max((points[1] - points[41]).length for points in (hands, shoulders))
    motion = (shoulders[21] - shoulders[13]).length
    turn = max(degrees(a.angle(b)) for left, right in zip(normals, normals[1:])
               for a, b in zip(left, right))
    print(path.stem, "ошибка и кадр", contact, "опоры", drift, "возврат", back,
          "ход плеча", motion, "локоть", (min(bends), max(bends)), "поворот нормали", turn,
          "длины (BU, кадр, кость, %)", max(lengths),
          "при удержании", max(row for row in lengths if 13 <= row[1] <= 29))
    if (max(contact[0], drift, back) >= .0002 or motion <= .01 or turn >= 45 or min(bends) <= 1
            or min(d for f, d in gap.items() if not 13 <= f <= 29) <= .0002):
        raise RuntimeError(f"Нарушены условия движения в {path.stem}")
    return inputs, max(lengths)[0]


def run(folder):
    create(False)
    target = animate(False)
    _, simple = measure(folder / "C1.1.blend", False, target)
    create(True)
    target = animate(True)
    before, slider = measure(folder / "Rigify.blend", True, target)
    # Меняем только разрешение решателя на копии с теми же ключами.
    rig = bpy.data.objects["rig"]
    constraints = [c for c in rig.pose.bones["MCH-forearm_ik.L"].constraints if c.type == "IK"]
    if len(constraints) != 2 or not all(c.use_stretch for c in constraints):
        raise RuntimeError("Изменились ограничения IK, сверьте настройки Rigify")
    for constraint in constraints:
        constraint.use_stretch = False
    after, fixed = measure(folder / "Rigify-fixed.blend", True, target)
    if before != after or max(simple, fixed) >= .0002:
        raise RuntimeError("Проверьте входные каналы и длины звеньев")
    status = "вне допуска" if slider >= .0002 else "в пределах допуска"
    print(f"Каналы совпали. Длины при одном IK_Stretch = 0 {status}.")


if __name__ == "__main__":
    if not bpy.app.background or bpy.data.filepath:
        raise RuntimeError("Запустите отдельный фоновый Blender без открытого файла")
    with TemporaryDirectory() as directory:
        run(Path(directory))
