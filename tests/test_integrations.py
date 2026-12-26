import pytest
from agents.integrations import Integrations, VisibleText
from config.settings import IntegrationConfig


async def deny(_):
    return False


async def test_integrations_default_off(tmp_path):
    assert not Integrations(IntegrationConfig(), tmp_path, deny).tools
    opts = IntegrationConfig(
        web_hosts=["example.org"], camera=True, screen=True, apps={"text": "/bin/false"}
    )
    a = Integrations(opts, tmp_path, deny)
    for url in [
        "http://example.org",
        "https://example.org.other.test",
        "https://example.org:8181",
        "https://name@example.org",
    ]:
        with pytest.raises(PermissionError):
            await a.research(url)
    assert await a.research("https://example.org") == "Cancelled."
    assert await a.camera("") == "Cancelled."
    assert await a.screen("") == "Cancelled."
    assert await a.launch("text") == "Cancelled."


def test_web_text():
    p = VisibleText()
    p.feed("<script>not visible</script><article>public text</article>")
    assert p.parts == ["public text"]
