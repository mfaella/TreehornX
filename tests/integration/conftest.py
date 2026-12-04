"""Every integration test runs in a new pysmt environment: the systems of two tests use the same predicate names
(`THX<id>_<n>`) with other types, and pysmt gives a symbol name one type per environment."""

from collections.abc import Iterator

import pytest

from reset_env import restore, snapshot


@pytest.fixture(autouse=True)
def fresh_env() -> Iterator[None]:
    saved = snapshot()
    yield
    restore(saved)
