"""The trit-list arithmetic, and the integer shortcuts the CPU uses, agree."""
import random

import pytest

from trisc import (LIM, MOD, W, add, compare, from_int, mul, neg, shift, shl, shr,
                   sub, tand, tor, to_int, tritwise, wrap)

rng = random.Random(7)
EDGES = [0, 1, -1, 2, 3, -3, 13, 9841, -9841, 9842, LIM, -LIM, LIM - 1, 1 - LIM]


def test_readme_self_test():
    """The self-test printed in README section 11."""
    w = lambda n: to_int(from_int(n))
    for _ in range(2000):
        a, b = rng.randint(-10**8, 10**8), rng.randint(-10**8, 10**8)
        A, B = from_int(a), from_int(b)
        assert to_int(add(A, B)) == w(a + b)
        assert to_int(sub(A, B)) == w(a - b)
        assert to_int(mul(A, B)) == w(a * b)
        assert compare(A, B) == (a > b) - (a < b)


@pytest.mark.parametrize("n", EDGES + [LIM + 1, -LIM - 1, MOD, 5 * MOD + 17])
def test_roundtrip_and_wrap(n):
    assert to_int(from_int(n)) == wrap(n)
    assert all(t in (-1, 0, 1) for t in from_int(n))
    assert len(from_int(n)) == W


def test_wraparound_is_a_clock():
    assert to_int(add(from_int(LIM), from_int(1))) == -LIM
    assert to_int(sub(from_int(-LIM), from_int(1))) == LIM
    assert to_int(neg(from_int(-LIM))) == LIM       # the range is symmetric


def test_extreme_operands():
    for a in EDGES:
        for b in EDGES:
            A, B = from_int(a), from_int(b)
            assert to_int(add(A, B)) == wrap(a + b)
            assert to_int(mul(A, B)) == wrap(a * b)
            assert compare(A, B) == (a > b) - (a < b)


def test_integer_shift_matches_trit_shift():
    for x in EDGES + [rng.randint(-LIM, LIM) for _ in range(500)]:
        for n in range(-22, 23):
            assert shift(x, n) == to_int(shl(from_int(x), n)), (x, n)
            assert shift(x, -n) == to_int(shr(from_int(x), n)), (x, n)


def test_shift_rounds_to_nearest():
    assert (shift(14, -1), shift(-14, -1), shift(5, -1), shift(5, 2)) == (5, -5, 2, 45)


def test_tritwise_matches_tand_tor():
    for _ in range(500):
        x, y = rng.randint(-LIM, LIM), rng.randint(-LIM, LIM)
        X, Y = from_int(x), from_int(y)
        assert tritwise(x, y, min) == to_int(tand(X, Y))
        assert tritwise(x, y, max) == to_int(tor(X, Y))


def test_documented_tand_tor_example():
    assert to_int(tand(from_int(5), from_int(-2))) == -4
    assert to_int(tor(from_int(5), from_int(-2))) == 7
