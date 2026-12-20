"""Accuracy tests for the TDOA solver.

These double as a benchmark: if you change tdoa.py, run
    pytest -q tests/test_tdoa.py
and check the error stays within the asserted limits.
"""
import math
import random

from app.tdoa import Observation, solve

C = 340.0


def make_scene(rng, n_nodes, n_echo=0, jitter_s=0.0005):
    nodes = [(rng.uniform(-700, 700), rng.uniform(-700, 700)) for _ in range(n_nodes)]
    sx, sy = rng.uniform(-500, 500), rng.uniform(-500, 500)
    obs = []
    for i, (x, y) in enumerate(nodes):
        t = math.hypot(x - sx, y - sy) / C + rng.gauss(0, jitter_s)
        if i < n_echo:
            t += rng.uniform(0.05, 0.3)   # echo: late arrival
        obs.append(Observation(str(i), x, y, t))
    t0 = min(o.t for o in obs)
    for o in obs:
        o.t -= t0
    return obs, (sx, sy)


def test_exact_three_nodes_inside_polygon():
    # Source inside a triangle of nodes, no noise: must be found almost exactly.
    nodes = [(-500, -400), (600, -300), (0, 600)]
    sx, sy = 50, 20
    obs = [Observation(str(i), x, y, math.hypot(x - sx, y - sy) / C) for i, (x, y) in enumerate(nodes)]
    sol = solve(obs, C)
    assert sol is not None
    assert math.hypot(sol.x - sx, sol.y - sy) < 1.0


def test_clean_scenes_are_sub_metre():
    rng = random.Random(42)
    errs = []
    for _ in range(40):
        obs, (sx, sy) = make_scene(rng, rng.randint(4, 10))
        sol = solve(obs, C)
        errs.append(math.hypot(sol.x - sx, sol.y - sy))
    errs.sort()
    assert errs[len(errs) // 2] < 1.0       # median under 1 m with 0.5 ms jitter
    assert errs[int(len(errs) * 0.9)] < 5.0


def test_ransac_rejects_echoes():
    rng = random.Random(7)
    errs, caught = [], 0
    for _ in range(40):
        obs, (sx, sy) = make_scene(rng, rng.randint(8, 12), n_echo=2)
        sol = solve(obs, C)
        errs.append(math.hypot(sol.x - sx, sol.y - sy))
        caught += {"0", "1"} <= set(sol.outliers)
    errs.sort()
    assert errs[len(errs) // 2] < 1.5
    assert caught >= 30                      # both echoes flagged in most scenes


def test_too_few_nodes_returns_none():
    assert solve([Observation("a", 0, 0, 0), Observation("b", 100, 0, 0.1)], C) is None
