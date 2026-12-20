"""Agenda entry API integration tests against PostgreSQL."""

import asyncio
import os
from collections.abc import AsyncIterator, Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app import auth as auth_module
from app.db import get_session
from app.main import app
from app.models import Account, AgendaEntry, ForecastItem, User
from app.rate_limit import limiter

TEST_DATABASE_URL = os.environ.get("LOOKOUT_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    TEST_DATABASE_URL is None,
    reason="LOOKOUT_TEST_DATABASE_URL is required for PostgreSQL integration tests",
)

ADMIN_EMAIL = "bootstrap-admin@example.com"
ADMIN_PASSWORD = "bootstrap-password-123"
MEMBER_EMAIL = "member@example.com"
MEMBER_PASSWORD = "member-password-123"


@pytest.fixture
def clean_database(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[None]:
    assert TEST_DATABASE_URL is not None
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    sessionmaker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def get_test_session() -> AsyncIterator[AsyncSession]:
        async with sessionmaker() as session:
            yield session

    app.dependency_overrides[get_session] = get_test_session
    monkeypatch.setattr(auth_module, "AsyncSessionLocal", sessionmaker)
    monkeypatch.setattr(auth_module.get_settings(), "bootstrap_admin_email", ADMIN_EMAIL)
    monkeypatch.setattr(
        auth_module.get_settings(),
        "bootstrap_admin_password",
        SecretStr(ADMIN_PASSWORD),
    )

    async def clear_data() -> None:
        async with sessionmaker() as session:
            # Forecast items reference accounts with ON DELETE RESTRICT.
            await session.execute(delete(AgendaEntry))
            await session.execute(delete(ForecastItem))
            await session.execute(delete(Account))
            await session.execute(delete(User))
            await session.commit()

    asyncio.run(clear_data())
    limiter.reset()
    try:
        yield
    finally:
        asyncio.run(clear_data())
        asyncio.run(engine.dispose())
        app.dependency_overrides.pop(get_session, None)


def _login(client: TestClient, email: str, password: str) -> None:
    response = client.post(
        "/api/auth/cookie/login",
        data={"username": email, "password": password},
    )
    assert response.status_code == 204


def _login_admin(client: TestClient) -> None:
    _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)


def _create_member(admin_client: TestClient) -> int:
    response = admin_client.post(
        "/api/users",
        json={"email": MEMBER_EMAIL, "password": MEMBER_PASSWORD},
    )
    assert response.status_code == 201
    return response.json()["id"]


def _payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "title": "Loan approved",
        "date": "2026-05-01",
    }
    payload.update(overrides)
    return payload


def _post_entry(client: TestClient, **overrides: object) -> dict[str, object]:
    response = client.post("/api/agenda-entries", json=_payload(**overrides))
    assert response.status_code == 201, response.text
    return response.json()


def test_agenda_entry_endpoints_require_authentication(clean_database: None) -> None:
    with TestClient(app) as client:
        assert client.get("/api/agenda-entries").status_code == 401
        assert client.get("/api/agenda-entries/1").status_code == 401
        assert client.post("/api/agenda-entries", json=_payload()).status_code == 401
        assert client.patch("/api/agenda-entries/1", json={"title": "Denied"}).status_code == 401
        assert client.delete("/api/agenda-entries/1").status_code == 401


def test_member_and_admin_can_crud_agenda_entries(clean_database: None) -> None:
    with TestClient(app) as admin_client:
        _login_admin(admin_client)
        _create_member(admin_client)

        with TestClient(app) as member_client:
            _login(member_client, MEMBER_EMAIL, MEMBER_PASSWORD)

            created = _post_entry(member_client)
            entry_id = created["id"]
            assert created["title"] == "Loan approved"
            assert created["date"] == "2026-05-01"
            assert created["notes"] is None
            assert created["created_at"] is not None

            fetched = member_client.get(f"/api/agenda-entries/{entry_id}")
            assert fetched.status_code == 200
            assert fetched.json() == created

            listed = member_client.get("/api/agenda-entries")
            assert listed.status_code == 200
            assert [entry["id"] for entry in listed.json()] == [entry_id]

            patched = member_client.patch(
                f"/api/agenda-entries/{entry_id}",
                json={
                    "title": "Akte signed",
                    "date": "2026-06-15",
                    "notes": "Notary at 10:00",
                },
            )
            assert patched.status_code == 200
            assert patched.json()["title"] == "Akte signed"
            assert patched.json()["date"] == "2026-06-15"
            assert patched.json()["notes"] == "Notary at 10:00"

            deleted = member_client.delete(f"/api/agenda-entries/{entry_id}")
            assert deleted.status_code == 204
            assert member_client.get(f"/api/agenda-entries/{entry_id}").status_code == 404

        # The administrator can create, read, update and delete the same shared data.
        admin_created = _post_entry(
            admin_client,
            title="House keys",
            date="2026-07-01",
            notes="Pick up from agent",
        )
        admin_id = admin_created["id"]
        assert admin_client.get(f"/api/agenda-entries/{admin_id}").status_code == 200
        admin_patched = admin_client.patch(
            f"/api/agenda-entries/{admin_id}",
            json={"title": "Keys received"},
        )
        assert admin_patched.status_code == 200
        assert admin_patched.json()["title"] == "Keys received"
        assert admin_client.delete(f"/api/agenda-entries/{admin_id}").status_code == 204
        assert admin_client.get(f"/api/agenda-entries/{admin_id}").status_code == 404


def test_ordering_and_date_filters(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)

        late = _post_entry(client, title="Late", date="2026-03-01")
        early = _post_entry(client, title="Early", date="2026-01-01")
        early_tie = _post_entry(client, title="Early tie", date="2026-01-01")
        middle = _post_entry(client, title="Middle", date="2026-02-01")

        ordered = client.get("/api/agenda-entries")
        assert ordered.status_code == 200
        assert [entry["id"] for entry in ordered.json()] == [
            early["id"],
            early_tie["id"],
            middle["id"],
            late["id"],
        ]

        # Filters are inclusive on both ends.
        from_early = client.get(
            "/api/agenda-entries",
            params={"from_date": "2026-01-01"},
        )
        assert from_early.status_code == 200
        assert [entry["id"] for entry in from_early.json()] == [
            early["id"],
            early_tie["id"],
            middle["id"],
            late["id"],
        ]

        from_middle = client.get(
            "/api/agenda-entries",
            params={"from_date": "2026-02-01"},
        )
        assert from_middle.status_code == 200
        assert [entry["id"] for entry in from_middle.json()] == [middle["id"], late["id"]]

        to_middle = client.get(
            "/api/agenda-entries",
            params={"to_date": "2026-02-01"},
        )
        assert to_middle.status_code == 200
        assert [entry["id"] for entry in to_middle.json()] == [
            early["id"],
            early_tie["id"],
            middle["id"],
        ]

        same_day = client.get(
            "/api/agenda-entries",
            params={"from_date": "2026-02-01", "to_date": "2026-02-01"},
        )
        assert same_day.status_code == 200
        assert [entry["id"] for entry in same_day.json()] == [middle["id"]]

        window = client.get(
            "/api/agenda-entries",
            params={"from_date": "2026-01-02", "to_date": "2026-02-28"},
        )
        assert window.status_code == 200
        assert [entry["id"] for entry in window.json()] == [middle["id"]]

        empty = client.get(
            "/api/agenda-entries",
            params={"from_date": "2026-04-01", "to_date": "2026-04-30"},
        )
        assert empty.status_code == 200
        assert empty.json() == []

        invalid_range = client.get(
            "/api/agenda-entries",
            params={"from_date": "2026-02-02", "to_date": "2026-02-01"},
        )
        assert invalid_range.status_code == 422

        bad_from = client.get("/api/agenda-entries", params={"from_date": "not-a-date"})
        assert bad_from.status_code == 422
        bad_to = client.get("/api/agenda-entries", params={"to_date": "2026-13-01"})
        assert bad_to.status_code == 422


def test_title_validation_and_trimming(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)

        for bad in ("", "   ", "\t\n"):
            response = client.post("/api/agenda-entries", json=_payload(title=bad))
            assert response.status_code == 422, bad

        missing = client.post("/api/agenda-entries", json={"date": "2026-05-01"})
        assert missing.status_code == 422

        too_long = client.post("/api/agenda-entries", json=_payload(title="x" * 201))
        assert too_long.status_code == 422

        max_length = _post_entry(client, title="x" * 200)
        assert max_length["title"] == "x" * 200

        created = _post_entry(client, title="  Loan approved  ")
        assert created["title"] == "Loan approved"
        entry_id = created["id"]

        blank_patch = client.patch(
            f"/api/agenda-entries/{entry_id}",
            json={"title": "   "},
        )
        assert blank_patch.status_code == 422

        long_patch = client.patch(
            f"/api/agenda-entries/{entry_id}",
            json={"title": "y" * 201},
        )
        assert long_patch.status_code == 422

        trimmed_patch = client.patch(
            f"/api/agenda-entries/{entry_id}",
            json={"title": "  Akte signed  "},
        )
        assert trimmed_patch.status_code == 200
        assert trimmed_patch.json()["title"] == "Akte signed"


def test_notes_optional_and_clearable(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)

        without_notes = _post_entry(client)
        assert without_notes["notes"] is None

        explicit_notes = _post_entry(
            client,
            notes="  Keep the exact text\nwith lines  ",
        )
        assert explicit_notes["notes"] == "  Keep the exact text\nwith lines  "

        empty_notes = _post_entry(client, notes="")
        assert empty_notes["notes"] == ""

        entry_id = explicit_notes["id"]
        updated = client.patch(
            f"/api/agenda-entries/{entry_id}",
            json={"notes": "Bring ID"},
        )
        assert updated.status_code == 200
        assert updated.json()["notes"] == "Bring ID"

        cleared = client.patch(
            f"/api/agenda-entries/{entry_id}",
            json={"notes": None},
        )
        assert cleared.status_code == 200
        assert cleared.json()["notes"] is None

        bad_notes = client.post("/api/agenda-entries", json=_payload(notes=123))
        assert bad_notes.status_code == 422


def test_not_found(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)

        assert client.get("/api/agenda-entries/9999").status_code == 404
        assert client.patch("/api/agenda-entries/9999", json={"title": "Gone"}).status_code == 404
        assert client.delete("/api/agenda-entries/9999").status_code == 404


def test_patch_partial_update_and_explicit_nulls(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)

        created = _post_entry(
            client,
            title="Loan approved",
            date="2026-05-01",
            notes="Bank letter",
        )
        entry_id = created["id"]

        title_only = client.patch(
            f"/api/agenda-entries/{entry_id}",
            json={"title": "Loan approved by bank"},
        )
        assert title_only.status_code == 200
        assert title_only.json()["title"] == "Loan approved by bank"
        assert title_only.json()["date"] == "2026-05-01"
        assert title_only.json()["notes"] == "Bank letter"

        date_only = client.patch(
            f"/api/agenda-entries/{entry_id}",
            json={"date": "2026-05-03"},
        )
        assert date_only.status_code == 200
        assert date_only.json()["title"] == "Loan approved by bank"
        assert date_only.json()["date"] == "2026-05-03"
        assert date_only.json()["notes"] == "Bank letter"

        empty = client.patch(f"/api/agenda-entries/{entry_id}", json={})
        assert empty.status_code == 200
        assert empty.json()["title"] == "Loan approved by bank"
        assert empty.json()["date"] == "2026-05-03"
        assert empty.json()["notes"] == "Bank letter"

        for field in ("title", "date"):
            rejected = client.patch(
                f"/api/agenda-entries/{entry_id}",
                json={field: None},
            )
            assert rejected.status_code == 422, field

        for bad_date in ("not-a-date", "2026-13-01", "2026-02-30", True, None):
            response = client.post(
                "/api/agenda-entries",
                json=_payload(date=bad_date),
            )
            assert response.status_code == 422, bad_date

            patched = client.patch(
                f"/api/agenda-entries/{entry_id}",
                json={"date": bad_date},
            )
            assert patched.status_code == 422, bad_date

        unchanged = client.get(f"/api/agenda-entries/{entry_id}").json()
        assert unchanged["title"] == "Loan approved by bank"
        assert unchanged["date"] == "2026-05-03"
        assert unchanged["notes"] == "Bank letter"


def test_unknown_fields_rejected(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        created = _post_entry(client)
        entry_id = created["id"]

        for extra in (
            {"goal_type": "pot_target"},
            {"goal_amount_cents": 1000},
            {"priority": 1},
            {"scenario_id": 1},
            {"unexpected": "value"},
        ):
            response = client.post(
                "/api/agenda-entries",
                json=_payload(**extra),
            )
            assert response.status_code == 422, extra

            patched = client.patch(
                f"/api/agenda-entries/{entry_id}",
                json=extra,
            )
            assert patched.status_code == 422, extra

        listed = client.get("/api/agenda-entries")
        assert listed.status_code == 200
        assert [entry["id"] for entry in listed.json()] == [entry_id]
        assert listed.json()[0]["title"] == "Loan approved"


def test_deleted_entry_is_gone(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        kept = _post_entry(client, title="Kept")
        removed = _post_entry(client, title="Removed")

        assert client.delete(f"/api/agenda-entries/{removed['id']}").status_code == 204
        assert client.get(f"/api/agenda-entries/{removed['id']}").status_code == 404
        assert client.delete(f"/api/agenda-entries/{removed['id']}").status_code == 404

        listed = client.get("/api/agenda-entries")
        assert listed.status_code == 200
        assert [entry["id"] for entry in listed.json()] == [kept["id"]]
