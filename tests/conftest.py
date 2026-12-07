import pytest

from analysis.db import DATA
from plantdata import generate


@pytest.fixture(scope="session", autouse=True)
def data():
    """Regenerate the synthetic data once per test session (deterministic seed)."""
    tables = generate.build()
    generate.write_tables(tables, DATA)
    return tables
