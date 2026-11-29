import bpy
from mathutils import Vector


def build_horse_armature(col):
    """
    Create hierarchical mechanical armature matching exact blueprint pivot centers
    so static renders use clean Rest Pose AND animations articulate every joint smoothly!
    """
    arm_data = bpy.data.armatures.new("Horse_Armature_Data")
    arm_obj = bpy.data.objects.new("Horse_Armature", arm_data)
    col.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")

    eb = arm_data.edit_bones

    def add_bone(name, head, tail, parent=None, connect=False):
        b = eb.new(name)
        b.head = Vector(head)
        b.tail = Vector(tail)
        if parent:
            b.parent = parent
            b.use_connect = connect
        return b

    root = add_bone("Bone_Root", (0.0, 0.15, 0.0), (0.0, 0.15, 0.25))
    spine = add_bone("Bone_Spine", (0.0, 0.15, 1.05), (0.0, -0.15, 1.15), parent=root)

    # Neck & Head chain
    neck1 = add_bone("Bone_Neck_1", (0.0, -0.15, 1.28), (0.0, -0.44, 1.50), parent=spine)
    neck2 = add_bone("Bone_Neck_2", (0.0, -0.44, 1.50), (0.0, -0.71, 1.68), parent=neck1, connect=True)
    head = add_bone("Bone_Head", (0.0, -0.71, 1.68), (0.0, -0.82, 1.38), parent=neck2, connect=True)
    add_bone("Bone_Ear_L", (-0.072, -0.76, 1.76), (-0.102, -0.97, 2.00), parent=head)
    add_bone("Bone_Ear_R", (0.072, -0.76, 1.76), (0.102, -0.97, 2.00), parent=head)

    # Tail chain
    t1 = add_bone("Bone_Tail_1", (0.0, 0.84, 1.16), (0.0, 0.94, 1.02), parent=spine)
    t2 = add_bone("Bone_Tail_2", (0.0, 0.94, 1.02), (0.0, 0.98, 0.72), parent=t1, connect=True)
    add_bone("Bone_Tail_3", (0.0, 0.98, 0.72), (0.0, 0.98, 0.34), parent=t2, connect=True)

    # Front Left (Lifted Prance)
    fl_up = add_bone("Bone_FL_Upper", (-0.108, -0.18, 0.74), (-0.108, -0.45, 0.43), parent=spine)
    fl_lo = add_bone("Bone_FL_Lower", (-0.108, -0.45, 0.43), (-0.108, -0.31, 0.16), parent=fl_up, connect=True)
    add_bone("Bone_FL_Hoof", (-0.108, -0.31, 0.16), (-0.108, -0.26, 0.08), parent=fl_lo, connect=True)

    # Front Right (Planted)
    fr_up = add_bone("Bone_FR_Upper", (0.108, -0.18, 0.74), (0.108, -0.09, 0.39), parent=spine)
    fr_lo = add_bone("Bone_FR_Lower", (0.108, -0.09, 0.39), (0.108, -0.10, 0.14), parent=fr_up, connect=True)
    add_bone("Bone_FR_Hoof", (0.108, -0.10, 0.14), (0.108, -0.10, 0.00), parent=fr_lo, connect=True)

    # Hind Left (Planted Forward Stance)
    bl_up = add_bone("Bone_BL_Upper", (-0.115, 0.52, 0.78), (-0.115, 0.47, 0.60), parent=spine)
    bl_gk = add_bone("Bone_BL_Gaskin", (-0.115, 0.47, 0.60), (-0.115, 0.71, 0.36), parent=bl_up, connect=True)
    bl_cn = add_bone("Bone_BL_Cannon", (-0.115, 0.71, 0.36), (-0.115, 0.62, 0.13), parent=bl_gk, connect=True)
    add_bone("Bone_BL_Hoof", (-0.115, 0.62, 0.13), (-0.115, 0.61, 0.00), parent=bl_cn, connect=True)

    # Hind Right (Planted Trailing Stance)
    br_up = add_bone("Bone_BR_Upper", (0.115, 0.52, 0.78), (0.115, 0.48, 0.60), parent=spine)
    br_gk = add_bone("Bone_BR_Gaskin", (0.115, 0.48, 0.60), (0.115, 0.77, 0.36), parent=br_up, connect=True)
    br_cn = add_bone("Bone_BR_Cannon", (0.115, 0.77, 0.36), (0.115, 0.70, 0.13), parent=br_gk, connect=True)
    add_bone("Bone_BR_Hoof", (0.115, 0.70, 0.13), (0.115, 0.69, 0.00), parent=br_cn, connect=True)

    bpy.ops.object.mode_set(mode="OBJECT")
    return arm_obj
