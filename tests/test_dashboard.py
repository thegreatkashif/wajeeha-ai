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
