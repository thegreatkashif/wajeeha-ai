from pathlib import Path
import subprocess
import sys


def test_offline_demo_runs_real_entrypoint(tmp_path):
    root = Path(__file__).resolve().parents[1]
    run = subprocess.run([sys.executable, str(root / 'cli.py'), 'demo'], cwd=tmp_path, capture_output=True, text=True, timeout=20)
    assert run.returncode == 0, run.stderr
    assert 'scripted model' in run.stdout
    assert 'demo.favorite_color = blue' in run.stdout
    assert 'Temporary memory removed' in run.stdout
    assert not list(tmp_path.iterdir())


def test_lightweight_config_uses_no_semantic_model(monkeypatch, tmp_path):
    import asyncio
    from cli import _build_orchestrator
    from config.settings import get_config, get_secrets
    from memory.semantic import DisabledSemanticMemory
    monkeypatch.chdir(tmp_path)
    cfg = get_config().model_copy(deep=True)
    cfg.memory.semantic.enabled = False
    cfg.agents.home.enabled = False
    cfg.agents.coding.enabled = False
    monkeypatch.setattr('cli.get_config', lambda: cfg)
    orch = asyncio.run(_build_orchestrator())
    try:
        assert isinstance(orch._semantic, DisabledSemanticMemory)
        assert not (tmp_path / 'data' / 'chroma').exists()
    finally:
        orch._long_term.close()
