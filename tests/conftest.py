"""pytest set-up: make the repo root importable and provide the `need_c` fixture."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import trisc  # noqa: E402


@pytest.fixture(scope="session")
def need_c():
    """Tests that compare the two engines need the compiled one.
    Locally they skip if it is not built; in CI (TRISC_REQUIRE_C=1) that is a failure."""
    if trisc._fast is None:
        if os.environ.get("TRISC_REQUIRE_C"):
            pytest.fail("the C engine is not built or not loadable (python3 build.py)")
        pytest.skip("C engine not built: run python3 build.py")
