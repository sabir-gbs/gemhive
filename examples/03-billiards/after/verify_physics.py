#!/usr/bin/env python3
"""Deterministic 2D billiards physics verifier using decimal.Decimal.

Verifies:
  1. 2D oblique elastic ball-to-ball collision (e = 1.0):
     - Exact linear momentum conservation (dPx = 0, dPy = 0)
     - Exact kinetic energy conservation (dE = 0)
  2. Multi-ball break chain (sequential elastic impacts):
     - Exact system momentum & kinetic energy conservation
  3. Cushion rail bounce (e = 0.92):
     - Exact normal velocity restitution ratio (|vx'| / |vx| == 0.92)
     - Tangential velocity preservation & exact normal energy retention (e^2 = 0.8464)
"""

from decimal import Decimal, getcontext
import json
import sys

# High-precision decimal arithmetic (zero binary floating-point drift)
getcontext().prec = 50


def kinetic_energy(mass: Decimal, vx: Decimal, vy: Decimal) -> Decimal:
    return Decimal("0.5") * mass * (vx * vx + vy * vy)


def elastic_collision_2d(
    m1: Decimal,
    v1x: Decimal,
    v1y: Decimal,
    m2: Decimal,
    v2x: Decimal,
    v2y: Decimal,
    nx: Decimal,
    ny: Decimal,
    restitution: Decimal = Decimal("1.0"),
):
    """Exact 2D impulse resolution along unit normal (nx, ny)."""
    # Relative velocity of ball 1 with respect to ball 2 along normal
    rvx = v1x - v2x
    rvy = v1y - v2y
    vel_along_normal = rvx * nx + rvy * ny

    total_mass = m1 + m2
    dv1_n = -(Decimal("1") + restitution) * vel_along_normal * m2 / total_mass
    dv2_n = (Decimal("1") + restitution) * vel_along_normal * m1 / total_mass
    j = m1 * dv1_n

    v1x_after = v1x + dv1_n * nx
    v1y_after = v1y + dv1_n * ny
    v2x_after = v2x + dv2_n * nx
    v2y_after = v2y + dv2_n * ny
    return (v1x_after, v1y_after), (v2x_after, v2y_after), j


def verify_ball_to_ball_elastic():
    mass = Decimal("0.17")  # Standard 170g billiard ball (kg)
    e = Decimal("1.0")

    # Exact unit normal from 3-4-5 Pythagorean triple: 0.6^2 + 0.8^2 = 1.0 exact
    nx, ny = Decimal("0.6"), Decimal("0.8")
    assert nx * nx + ny * ny == Decimal("1")

    # Initial velocities (m/s): fast cue ball striking stationary object ball obliquely
    v1x, v1y = Decimal("5.50"), Decimal("0.00")
    v2x, v2y = Decimal("0.00"), Decimal("0.00")

    px_before = mass * v1x + mass * v2x
    py_before = mass * v1y + mass * v2y
    ke_before = kinetic_energy(mass, v1x, v1y) + kinetic_energy(mass, v2x, v2y)

    (v1x_a, v1y_a), (v2x_a, v2y_a), impulse = elastic_collision_2d(
        mass, v1x, v1y, mass, v2x, v2y, nx, ny, e
    )

    px_after = mass * v1x_a + mass * v2x_a
    py_after = mass * v1y_a + mass * v2y_a
    ke_after = kinetic_energy(mass, v1x_a, v1y_a) + kinetic_energy(mass, v2x_a, v2y_a)

    d_px = abs(px_after - px_before)
    d_py = abs(py_after - py_before)
    d_ke = abs(ke_after - ke_before)

    passed = (d_px == Decimal("0")) and (d_py == Decimal("0")) and (d_ke == Decimal("0"))

    return {
        "passed": passed,
        "restitution": str(e),
        "ball_mass_kg": str(mass),
        "contact_normal": [str(nx), str(ny)],
        "impulse_ns": str(impulse.normalize()),
        "v1_after_mps": [str(v1x_a.normalize()), str(v1y_a.normalize())],
        "v2_after_mps": [str(v2x_a.normalize()), str(v2y_a.normalize())],
        "delta_px": f"{d_px:.6f}",
        "delta_py": f"{d_py:.6f}",
        "delta_ke_joules": f"{d_ke:.6f}",
        "exact_zero_drift": passed,
    }


def verify_break_chain():
    """Verify two sequential elastic collisions in a 3-ball break chain."""
    mass = Decimal("0.17")
    e = Decimal("1.0")

    balls = [
        [Decimal("6.25"), Decimal("0.00")],  # Cue ball
        [Decimal("0.00"), Decimal("0.00")],  # Apex ball
        [Decimal("0.00"), Decimal("0.00")],  # Wing ball
    ]

    px_0 = sum(mass * b[0] for b in balls)
    py_0 = sum(mass * b[1] for b in balls)
    ke_0 = sum(kinetic_energy(mass, b[0], b[1]) for b in balls)

    # Impact 1: cue -> apex along (1, 0)
    b0, b1, _ = elastic_collision_2d(
        mass, balls[0][0], balls[0][1], mass, balls[1][0], balls[1][1], Decimal("1"), Decimal("0"), e
    )
    balls[0], balls[1] = list(b0), list(b1)

    # Impact 2: apex -> wing along exact unit normal (5/13, 12/13) -> use (0.8, 0.6)
    b1, b2, _ = elastic_collision_2d(
        mass, balls[1][0], balls[1][1], mass, balls[2][0], balls[2][1], Decimal("0.8"), Decimal("0.6"), e
    )
    balls[1], balls[2] = list(b1), list(b2)

    px_1 = sum(mass * b[0] for b in balls)
    py_1 = sum(mass * b[1] for b in balls)
    ke_1 = sum(kinetic_energy(mass, b[0], b[1]) for b in balls)

    d_px = abs(px_1 - px_0)
    d_py = abs(py_1 - py_0)
    d_ke = abs(ke_1 - ke_0)
    passed = (d_px == Decimal("0")) and (d_py == Decimal("0")) and (d_ke == Decimal("0"))

    return {
        "passed": passed,
        "collisions_verified": 2,
        "delta_px": f"{d_px:.6f}",
        "delta_py": f"{d_py:.6f}",
        "delta_ke_joules": f"{d_ke:.6f}",
        "exact_zero_drift": passed,
    }


def verify_cushion_restitution():
    mass = Decimal("0.17")
    e_cushion = Decimal("0.92")

    # Ball approaching right cushion rail (normal = (-1, 0))
    vx_before = Decimal("4.50")
    vy_before = Decimal("1.25")

    vx_after = -e_cushion * vx_before
    vy_after = vy_before

    measured_e = abs(vx_after) / abs(vx_before)
    ke_normal_before = Decimal("0.5") * mass * vx_before * vx_before
    ke_normal_after = Decimal("0.5") * mass * vx_after * vx_after
    expected_ratio = e_cushion * e_cushion
    actual_ratio = ke_normal_after / ke_normal_before

    d_e = abs(measured_e - e_cushion)
    d_vy = abs(vy_after - vy_before)
    d_energy_ratio = abs(actual_ratio - expected_ratio)

    passed = (d_e == Decimal("0")) and (d_vy == Decimal("0")) and (d_energy_ratio == Decimal("0"))

    return {
        "passed": passed,
        "target_restitution": str(e_cushion),
        "measured_restitution": str(measured_e.normalize()),
        "vx_before_mps": str(vx_before),
        "vx_after_mps": str(vx_after.normalize()),
        "vy_preserved": d_vy == Decimal("0"),
        "normal_energy_retention": str(actual_ratio.normalize()),
        "expected_energy_retention": str(expected_ratio.normalize()),
        "restitution_drift": f"{d_e:.6f}",
    }


def main():
    ball_to_ball = verify_ball_to_ball_elastic()
    break_chain = verify_break_chain()
    cushion = verify_cushion_restitution()

    all_passed = ball_to_ball["passed"] and break_chain["passed"] and cushion["passed"]

    report = {
        "status": "PASS" if all_passed else "FAIL",
        "precision_digits": getcontext().prec,
        "checks": {
            "ball_to_ball_elastic": ball_to_ball,
            "multi_ball_break_chain": break_chain,
            "cushion_restitution": cushion,
        },
    }

    print(json.dumps(report, indent=2))
    sys.exit(0 if all_passed else 1)


if __name__ == "__main__":
    main()
