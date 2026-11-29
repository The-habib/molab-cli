import math
from mathutils import Vector

# Global character proportions (meters, Z-up, -Y facing front camera, +X = viewer right / char left)
HEIGHT_TOTAL = 1.835

# Key vertical landmarks (Z)
Z_GROUND = 0.000
Z_ANKLE_L = 0.125
Z_ANKLE_R = 0.165
Z_KNEE_L = 0.485
Z_KNEE_R = 0.505
Z_HIP = 0.925
Z_WAIST = 1.045
Z_CHEST_MID = 1.290
Z_CHEST_TOP = 1.400
Z_SHOULDER = 1.445
Z_NECK_BASE = 1.465
Z_CHIN = 1.546
Z_NOSE_TIP = 1.616
Z_EYE = 1.646
Z_HAIRLINE = 1.694
Z_CRANIUM_TOP = 1.775
Z_USHNISHA_CENTER = Vector((0.0, 0.012, 1.778))

# Core skeletal joint keypoints for walking pose (matching media_1795951905294_6fa2f659.jpg)
# Right leg (-X, viewer left): lifted mid-stride behind/beside left leg
# Left leg (+X, viewer right): planted flat forward on Z=0
JOINTS = {
    "pelvis": Vector((0.0, 0.010, 0.935)),
    "waist": Vector((0.0, 0.012, 1.055)),
    "chest": Vector((0.0, 0.008, 1.295)),
    "neck": Vector((0.0, 0.006, 1.475)),
    "head": Vector((0.0, 0.000, 1.635)),
    # Shoulders
    "shoulder_R": Vector((-0.205, 0.015, 1.430)),
    "elbow_R": Vector((-0.268, -0.025, 1.155)),
    "wrist_R": Vector((-0.215, -0.105, 0.920)),   # tucked into right hand-warmer pocket
    "shoulder_L": Vector((0.205, 0.015, 1.430)),
    "elbow_L": Vector((0.268, -0.025, 1.155)),
    "wrist_L": Vector((0.215, -0.105, 0.920)),    # tucked into left hand-warmer pocket
    # Legs (stride)
    "hip_R": Vector((-0.100, 0.012, 0.915)),
    "knee_R": Vector((-0.125, -0.028, 0.505)),
    "ankle_R": Vector((-0.118, 0.045, 0.165)),
    "toe_R": Vector((-0.128, -0.075, 0.042)),     # pitched downward mid-step behind
    "hip_L": Vector((0.100, 0.004, 0.915)),
    "knee_L": Vector((0.115, -0.048, 0.485)),
    "ankle_L": Vector((0.112, -0.032, 0.122)),
    "toe_L": Vector((0.122, -0.168, 0.025)),      # planted flat forward
}


def torso_surface_point(z, theta, rx_extra=0.0, ry_extra=0.0):
    """
    Canonical smooth torso surface envelope at height z and azimuth theta
    (theta=0 -> -Y front, theta=+pi/2 -> +X char-left, theta=pi -> +Y back).
    """
    # Base anatomical chest/waist/hip ellipse widths
    if z >= 1.38:
        t = min(1.0, (z - 1.38) / 0.12)
        rx = 0.192 - 0.095 * (t ** 1.3)
        ry_f = 0.122 - 0.056 * (t ** 1.2)
        ry_b = 0.115 - 0.052 * (t ** 1.2)
        yc = 0.008 - 0.003 * t
    elif z >= 1.22:
        t = (z - 1.22) / 0.16
        rx = 0.172 + 0.020 * math.sin(t * math.pi * 0.5)
        ry_f = 0.114 + 0.014 * math.sin(t * math.pi * 0.7)
        ry_b = 0.106 + 0.012 * t
        yc = 0.008
    elif z >= 1.04:
        t = (z - 1.04) / 0.18
        rx = 0.156 + 0.016 * t
        ry_f = 0.104 + 0.010 * t
        ry_b = 0.100 + 0.006 * t
        yc = 0.010 - 0.002 * t
    else:
        t = max(0.0, (1.04 - z) / 0.16)
        rx = 0.156 + 0.022 * t
        ry_f = 0.104 + 0.010 * t
        ry_b = 0.100 + 0.018 * t
        yc = 0.010

    rx += rx_extra
    ry_f += ry_extra
    ry_b += ry_extra
    ct = math.cos(theta)
    st = math.sin(theta)
    ry = ry_f if ct >= 0.0 else ry_b
    # Slight sternum groove at front chest center, slight spine groove at back
    groove = 0.0
    if ct > 0.75 and 1.18 < z < 1.39:
        groove = -0.006 * ((ct - 0.75) / 0.25) ** 2
    elif ct < -0.75 and 1.05 < z < 1.42:
        groove = -0.008 * ((-ct - 0.75) / 0.25) ** 2
    x = rx * st
    y = yc - (ry + groove) * ct
    return Vector((x, y, z))
