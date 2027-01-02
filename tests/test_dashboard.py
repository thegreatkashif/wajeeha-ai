from aiohttp.test_utils import TestClient, TestServer
from dashboard.server import application
from cli import _build_orchestrator


async def test_dashboard_local_session(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    async with TestClient(TestServer(application("temporary", _build_orchestrator))) as client:
        assert (await client.get("/status")).status == 401
        assert (await client.post("/stop", json={})).status == 401
        headers = {"Authorization": "Bearer temporary"}

        async def call(endpoint, **data):
            response = await client.post("/" + endpoint, json=data, headers=headers)
            return await response.json()

        assert (await client.get("/status", headers=headers)).status == 200
        assert "Wajeeha" in (await call("chat", text="who are you"))["result"]
        assert not (await call("facts"))["facts"]


async def test_dashboard_rejects_invalid_request_bodies(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    async with TestClient(TestServer(application("temporary", _build_orchestrator))) as client:
        headers = {"Authorization": "Bearer temporary"}
        for body in (
            "", "{", "null", "[]", '"text"', "12", "true",
            "[" * 2000 + "]" * 2000, b"\xff",
        ):
            response = await client.post(
                "/chat", data=body, headers={**headers, "Content-Type": "application/json"}
            )
            assert response.status == 400, body
        for invalid_id in ([], {}, 1, None):
            response = await client.post(
                "/decision", json={"id": invalid_id}, headers=headers
            )
            assert response.status == 400
        response = await client.post("/decision", json={"id": "missing"}, headers=headers)
        assert response.status == 409
        response = await client.post(
            "/chat", data="{}", headers={**headers, "Content-Type": "application/json; charset=unknown"}
        )
        assert response.status == 400
        response = await client.post(
            "/chat", json={"text": "x" * 33000}, headers=headers
        )
        assert response.status == 413
        assert (await client.get("/status", headers=headers)).status == 200
