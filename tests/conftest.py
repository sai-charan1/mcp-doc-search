from pathlib import Path

import pytest

DOCS = Path(__file__).resolve().parent.parent / "examples" / "docs"


@pytest.fixture()
def docs_root():
    return DOCS
