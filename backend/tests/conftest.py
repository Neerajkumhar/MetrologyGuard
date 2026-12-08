from pathlib import Path
import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.db import set_engine
from app.seed import seed_initial_data
from app.storage import LocalStorageBackend, set_storage


@pytest.fixture()
def temp_db(tmp_path: Path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}",
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(engine)
    set_engine(engine)
    storage = LocalStorageBackend(tmp_path / "uploads")
    set_storage(storage)
    with Session(engine) as session:
        seed_initial_data(session)
    yield engine, storage
    set_engine(None)
    set_storage(None)
