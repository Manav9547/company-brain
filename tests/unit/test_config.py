"""Configuration layer and secret redaction. No database, no network."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS = PROJECT_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from app_config import (  # noqa: E402
    REQUIRED_VARS,
    SECRET_VARS,
    AppConfig,
    ConfigError,
    load_config,
    missing_required,
)

VALID_ENV = {
    "FALKORDB_HOST": "localhost",
    "FALKORDB_PORT": "6379",
    "FALKORDB_GRAPH_NAME": "CompanyBrainSmokeTest",
    "LLM_PROVIDER": "gemini",
    "LLM_MODEL": "gemini/gemini-3.5-flash-lite",
    "EMBEDDING_PROVIDER": "gemini",
    "EMBEDDING_MODEL": "gemini/gemini-embedding-001",
    "GEMINI_API_KEY": "sk-test-not-a-real-key-0123456789",
}


def run_script(name: str, *args: str, env_overrides: dict | None = None):
    """Run a script in a subprocess and return the CompletedProcess."""
    import os

    env = dict(os.environ)
    env.update(env_overrides or {})
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, str(SCRIPTS / name), *args],
        capture_output=True,
        text=True,
        cwd=PROJECT_ROOT,
        env=env,
        timeout=180,
    )


# -- Loading -----------------------------------------------------------


def test_valid_env_loads():
    config = load_config(VALID_ENV)
    assert config.falkordb_port == 6379
    assert config.llm_model == "gemini/gemini-3.5-flash-lite"
    assert config.embedding_dimension == 256


@pytest.mark.parametrize("missing_var", REQUIRED_VARS)
def test_each_missing_required_var_is_reported(missing_var):
    """Every required variable is named in the error when it is absent."""
    env = {k: v for k, v in VALID_ENV.items() if k != missing_var}
    assert missing_var in missing_required(env)
    with pytest.raises(ConfigError) as excinfo:
        load_config(env)
    assert missing_var in str(excinfo.value)


def test_placeholder_counts_as_missing():
    """A value left at REPLACE_WITH_... is not configuration."""
    env = dict(VALID_ENV, LLM_MODEL="REPLACE_WITH_VERIFIED_MODEL_ID")
    assert "LLM_MODEL" in missing_required(env)


def test_non_integer_port_fails_clearly():
    env = dict(VALID_ENV, FALKORDB_PORT="not-a-port")
    with pytest.raises(ConfigError, match="FALKORDB_PORT"):
        load_config(env)


def test_appconfig_defaults_are_safe():
    config = AppConfig(
        falkordb_host="localhost", falkordb_port=6379, falkordb_username=None
    )
    assert config.falkordb_password is None
    assert config.redacted()["GEMINI_API_KEY"] == "MISSING"


# -- Secrets -----------------------------------------------------------


def test_redacted_output_contains_no_secret_values():
    secret = VALID_ENV["GEMINI_API_KEY"]
    config = load_config(dict(VALID_ENV, FALKORDB_PASSWORD="hunter2"))
    rendered = " ".join(f"{k}={v}" for k, v in config.redacted().items())
    assert secret not in rendered
    assert "hunter2" not in rendered
    for name in SECRET_VARS:
        assert config.redacted()[name] in ("SET", "MISSING")


def test_repr_does_not_leak_secrets():
    """dataclass repr is used by pytest and loggers; it must stay clean."""
    config = load_config(dict(VALID_ENV, FALKORDB_PASSWORD="hunter2"))
    text = repr(config)
    assert VALID_ENV["GEMINI_API_KEY"] not in text
    assert "hunter2" not in text


def test_check_environment_output_has_no_secret():
    """The real script's stdout must not contain the configured key."""
    from dotenv import dotenv_values

    real_key = dotenv_values(PROJECT_ROOT / ".env").get("GEMINI_API_KEY", "")
    if not real_key or real_key.startswith("REPLACE_WITH"):
        pytest.skip("no real key configured in .env")
    result = run_script("check_environment.py")
    assert real_key not in result.stdout
    assert real_key not in result.stderr
    assert "SET" in result.stdout


def test_env_example_has_no_real_key():
    """.env.example is tracked by Git, so it must hold placeholders only."""
    from dotenv import dotenv_values

    example = dotenv_values(PROJECT_ROOT / ".env.example")
    assert example.get("GEMINI_API_KEY", "").startswith("REPLACE_WITH")
    assert not example.get("FALKORDB_PASSWORD")

    real_key = dotenv_values(PROJECT_ROOT / ".env").get("GEMINI_API_KEY", "")
    if real_key and not real_key.startswith("REPLACE_WITH"):
        text = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
        assert real_key not in text


# -- Failure modes (no graph required) ---------------------------------


def test_falkordb_check_fails_cleanly_when_unreachable():
    """A dead endpoint gives a non-zero exit and a readable reason."""
    result = run_script("check_falkordb.py", env_overrides={"FALKORDB_PORT": "6399"})
    assert result.returncode != 0
    assert "FAIL" in result.stdout


def test_inspect_fails_when_graph_absent():
    """Inspection must not report success against a graph that is not there."""
    result = run_script(
        "inspect_smoke_graph.py",
        env_overrides={"FALKORDB_GRAPH_NAME": "CompanyBrainNoSuchGraph__test"},
    )
    assert result.returncode != 0
    assert "FAIL" in result.stdout


def test_ingest_fails_without_credentials():
    """No key means a clean failure, not a silently skipped ingestion."""
    result = run_script(
        "ingest_smoke_document.py", env_overrides={"GEMINI_API_KEY": ""}
    )
    assert result.returncode != 0
    assert "FAIL" in result.stdout
