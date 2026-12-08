from sqlmodel import SQLModel, Session, create_engine, select


def test_init_and_seed_idempotent(tmp_path):
    from app.models import User, RuleConfig, SystemSettings, Inspection
    from app.seed import seed_initial_data
    from app.storage import LocalStorageBackend

    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        seed_initial_data(session)
        seed_initial_data(session)  # must remain idempotent

        users = session.exec(select(User)).all()
        rules = session.exec(select(RuleConfig)).all()
        settings = session.exec(select(SystemSettings)).all()
        inspections = session.exec(select(Inspection)).all()

    assert {u.role for u in users} == {"admin", "inspector"}
    assert len(rules) == 12  # R-01 .. R-12
    assert len(settings) == 1
    assert settings[0].min_blur_variance == 80.0
    assert settings[0].min_contrast_score == 25.0
    assert settings[0].min_font_ratio_pct == 1.5
    assert settings[0].min_ocr_confidence == 0.65
    assert len(inspections) >= 2

    storage = LocalStorageBackend(tmp_path / "uploads")
    key = storage.save_bytes("test/sample.txt", b"hello")
    assert storage.read_bytes(key) == b"hello"
    assert "/api/media/" in storage.public_url(key)
