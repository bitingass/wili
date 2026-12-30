"""Empty-hand swing shared by the front and rear views of wili_carry_run_loop."""

import math


# Every second frame of a 20-frame stride. In the side view the wrist travels
# mainly along the running direction. Treat that travel as depth, letting the
# elbow lead the return stroke and the wrist pass low beside the belt.
# (forward reach, elbow x/y, wrist x/y), measured outward/down from the shoulder.
_SWING = (
    ( 0.83, 11, 32,  7, 43),
    ( 1.00, 10, 29,  3, 38),
    ( 0.80, 11, 30,  6, 41),
    ( 0.24, 13, 31, 14, 53),
    (-0.56, 16, 24, 14, 57),
    (-0.95, 16, 20,  8, 51),
    (-1.00, 16, 19,  7, 51),
    (-0.67, 15, 24, 13, 55),
    ( 0.14, 13, 32, 15, 54),
    ( 0.61, 12, 33, 12, 48),
)


def project_swing(phase: float, side: int, shoulder: tuple[float, float], *, rear: bool):
    """Project one arm at a normalized stride phase. Screen right is +1."""
    # Periodic Catmull-Rom, with the other arm half a stride behind.
    u = (phase + (0.5 if side < 0 else 0.0)) % 1.0 * len(_SWING)
    i = int(u)
    t = u - i
    keys = [_SWING[(i + offset) % len(_SWING)] for offset in (-1, 0, 1, 2)]
    def interpolate(a: float, b: float, c: float, d: float) -> float:
        quadratic = 2 * a - 5 * b + 4 * c - d
        cubic = 3 * (b - c) + d - a
        return b + 0.5 * t * ((c - a) + t * (quadratic + t * cubic))

    depth, ex, ey, wx, wy = (interpolate(*column) for column in zip(*keys))

    # From behind, the returning elbow lifts toward the camera and the
    # advancing fist slips behind the cloak. Keep both shoulder sockets fixed.
    back = max(0.0, -depth)
    if rear:
        ey -= 3 + 3 * back
        wx += 10 * back - 6 * max(0.0, depth)
        wy -= 4 + 16 * back - 11 * max(0.0, depth)
    else:
        wx -= 4 * back

    x, y = shoulder
    elbow = (x + side * ex, y + ey)
    wrist = (x + side * wx, y + wy)
    # A foreshortened forearm still points down. Ease the fist rotation
    # toward neutral instead of rolling the glove over at maximum reach.
    angle = 0.78 * math.degrees(math.atan2(elbow[0] - wrist[0], wrist[1] - elbow[1]))
    near = -depth if rear else depth
    return elbow, wrist, 1.04 + 0.035 * near, 1.01 + 0.06 * near, 1.02 + 0.11 * near, angle, near
