import json

import httpx
import pytest

from agents.home_agent import HomeAgent


@pytest.mark.asyncio
async def test_home_read_only_and_denied_mutation():
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={'state': 'on', 'attributes': {}})
    async def deny(_):
        return False
    agent=HomeAgent('http://home.invalid', 'synthetic', confirm_fn=deny, transport=httpx.MockTransport(handler))
    try:
        assert 'on' in await agent.get_state('light.demo')
        assert 'cancelled' in await agent.turn_off('light.demo')
        assert [r.method for r in requests] == ['GET']
    finally:
        await agent.aclose()


@pytest.mark.asyncio
async def test_home_approved_mutation_and_bad_input():
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=[])
    async def approve(_):
        return True
    agent=HomeAgent('http://home.invalid', 'synthetic', confirm_fn=approve, transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(ValueError):
            await agent.turn_on('lock.demo')
        with pytest.raises(ValueError):
            await agent.get_state('../demo')
        with pytest.raises(ValueError):
            await agent.set_brightness('light.demo 256')
        assert not requests
        assert 'OK' in await agent.set_brightness('light.demo 55')
        assert requests[0].url.path == '/api/services/light/turn_on'
        assert json.loads(requests[0].content) == {'entity_id':'light.demo','brightness':55}
    finally:
        await agent.aclose()
