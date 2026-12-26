from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from dashboard.lan import application


async def test_lan_isolation():
    received = []

    async def chat(request):
        received.append(await request.json())
        return web.Response(text='{"message":{"content":"Hi"}}\n{"done":true}\n')

    fake = web.Application()
    fake.router.add_post("/api/chat", chat)
    async with TestServer(fake) as model:
        async with TestClient(
            TestServer(application(str(model.make_url("/")).rstrip("/"), subnet="127.0.0.0/8"))
        ) as client:
            assert (await client.get("/")).status == 200
            assert (await client.get("/healthz")).status == 200
            for path in ["/status", "/decision", "/stop", "/facts", "/api/chat"]:
                assert (await client.post(path)).status == 404
            assert (
                await client.post("/chat", json={"messages": [{"role": "system", "content": "hi"}]})
            ).status == 400
            assert (await client.get("/", headers={"Host": "attacker.test"})).status == 403
            assert (
                await client.get("/", headers={"Origin": "https://attacker.test"})
            ).status == 403
            for msg in ("close window", "سلام"):
                result = await client.post(
                    "/chat",
                    json={
                        "messages": [{"role": "user", "content": msg}],
                        "model": "other",
                        "tools": [1],
                    },
                )
                assert await result.text() == "Hi"
                assert len(received[-1]["messages"]) == 2
                assert received[-1]["model"] != "other" and "tools" not in received[-1]
    async with TestClient(TestServer(application("", subnet="192.168.1.0/24"))) as client:
        assert (await client.get("/")).status == 403
