"""Application configuration layer for Company Brain.

The GraphRAG SDK does not read ``.env`` on its own and does not recognise
this project's variable names. This module is the single place that reads
them, validates them, and hands explicit values to the SDK.

Secrets are held in a field that is excluded from ``repr()``. Nothing in
this module ever prints or returns a secret value -- only SET / MISSING.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"

# Variables whose values must never appear in any output.
SECRET_VARS = ("GEMINI_API_KEY", "FALKORDB_PASSWORD")

# Required for the smoke test to be able to run at all.
REQUIRED_VARS = (
    "FALKORDB_HOST",
    "FALKORDB_PORT",
    "FALKORDB_GRAPH_NAME",
    "LLM_PROVIDER",
    "LLM_MODEL",
    "EMBEDDING_PROVIDER",
    "EMBEDDING_MODEL",
    "GEMINI_API_KEY",
)

# Any value still carrying the placeholder text counts as not configured.
PLACEHOLDER_PREFIX = "REPLACE_WITH"


class ConfigError(RuntimeError):
    """Raised when configuration is missing or unusable."""


@dataclass(frozen=True)
class AppConfig:
    """Resolved, validated configuration for the Day 1 smoke test."""

    falkordb_host: str
    falkordb_port: int
    falkordb_username: str | None
    falkordb_password: str | None = field(repr=False, default=None)
    falkordb_graph_name: str = "CompanyBrainSmokeTest"
    # Benchmark data lives in its own graph. The Day 1 smoke document is
    # synthetic and must not be mixed into benchmark results, and keeping
    # them apart means a benchmark rebuild cannot disturb the Day 1 pass.
    falkordb_benchmark_graph_name: str = "CompanyBrainBenchmark"

    llm_provider: str = ""
    llm_model: str = ""
    embedding_provider: str = ""
    embedding_model: str = ""
    llm_api_key: str = field(repr=False, default="")

    # FalkorDB vector indexes are created with a fixed dimension, so the
    # embedder must be asked for exactly this many values. Verified at
    # runtime by the ingest script before anything is written.
    embedding_dimension: int = 256

    app_env: str = "development"
    log_level: str = "INFO"

    # Which registered traversal policy the HTTP layer runs. Server
    # controlled: no request field can change it. "production" is the
    # only value that needs no further opt-in, and any other value also
    # requires enable_eval_policies, so an evaluation policy takes two
    # deliberate settings rather than one typo.
    traversal_policy: str = "production"
    enable_eval_policies: bool = False

    def redacted(self) -> dict[str, str]:
        """Configuration rendered for logs: secrets become SET / MISSING."""
        return {
            "FALKORDB_HOST": self.falkordb_host,
            "FALKORDB_PORT": str(self.falkordb_port),
            "FALKORDB_USERNAME": self.falkordb_username or "(none)",
            "FALKORDB_PASSWORD": _state(self.falkordb_password),
            "FALKORDB_GRAPH_NAME": self.falkordb_graph_name,
            "FALKORDB_BENCHMARK_GRAPH_NAME": self.falkordb_benchmark_graph_name,
            "LLM_PROVIDER": self.llm_provider,
            "LLM_MODEL": self.llm_model,
            "EMBEDDING_PROVIDER": self.embedding_provider,
            "EMBEDDING_MODEL": self.embedding_model,
            "GEMINI_API_KEY": _state(self.llm_api_key),
            "EMBEDDING_DIMENSION": str(self.embedding_dimension),
            "APP_ENV": self.app_env,
            "LOG_LEVEL": self.log_level,
            "TRAVERSAL_POLICY": self.traversal_policy,
            "ENABLE_EVAL_POLICIES": str(self.enable_eval_policies),
        }


def _state(value: str | None) -> str:
    """SET / MISSING for a secret, never the value itself."""
    if not value or value.startswith(PLACEHOLDER_PREFIX):
        return "MISSING"
    return "SET"


def _clean(value: str | None) -> str:
    """Normalise a raw env value; placeholders are treated as absent."""
    value = (value or "").strip()
    if value.startswith(PLACEHOLDER_PREFIX):
        return ""
    return value


def load_env(env_path: Path | None = None) -> None:
    """Load ``.env`` explicitly. The SDK will not do this for us."""
    load_dotenv(dotenv_path=env_path or ENV_PATH, override=False)


def missing_required(environ: dict[str, str] | None = None) -> list[str]:
    """Names of required variables that are absent, empty, or placeholders."""
    env = environ if environ is not None else dict(os.environ)
    return [name for name in REQUIRED_VARS if not _clean(env.get(name))]


_TRUTHY = frozenset({"1", "true", "yes", "on"})
_FALSEY = frozenset({"", "0", "false", "no", "off"})

DEFAULT_TRAVERSAL_POLICY = "production"


def _truthy(value: str | None) -> bool:
    """Parse a boolean setting strictly.

    A value that is neither clearly true nor clearly false is a
    configuration error, not a false. "ENABLE_EVAL_POLICIES=maybe"
    silently meaning "no" is the kind of thing that hides a
    misconfigured evaluation run for a week.
    """
    cleaned = (_clean(value) or "").casefold()
    if cleaned in _TRUTHY:
        return True
    if cleaned in _FALSEY:
        return False
    raise ConfigError(
        f"ENABLE_EVAL_POLICIES must be one of "
        f"{sorted(_TRUTHY | (_FALSEY - {''}))}, got {value!r}"
    )


def resolve_traversal_policy_name(requested: str, eval_enabled: bool) -> str:
    """The policy name the HTTP layer will run, or a clear error.

    Absent means production. Anything else must name a policy in the
    closed registry, and a non-production one additionally requires
    ``ENABLE_EVAL_POLICIES``.

    Nothing here falls back silently. An unknown name, or an evaluation
    policy without its opt-in, is a configuration mistake: resolving it
    to production would leave an operator believing they were
    evaluating variant C while reading production results.
    """
    # Imported lazily: the registry pulls in the evidence layer, and
    # configuration should not drag that in at import time.
    from traversal_policy import PolicyError, get_policy

    if not requested:
        return DEFAULT_TRAVERSAL_POLICY
    try:
        policy = get_policy(requested)
    except PolicyError as exc:
        raise ConfigError(f"TRAVERSAL_POLICY is invalid: {exc}") from exc
    if not policy.production and not eval_enabled:
        raise ConfigError(
            f"TRAVERSAL_POLICY={requested!r} is an offline evaluation "
            "policy and is not enabled. Set ENABLE_EVAL_POLICIES=true to "
            "run it, and only against an isolated evaluation graph. It is "
            "not authorized for production."
        )
    return policy.name


def load_config(
    environ: dict[str, str] | None = None,
    *,
    require: bool = True,
) -> AppConfig:
    """Build an :class:`AppConfig` from the environment.

    Args:
        environ: Mapping to read instead of ``os.environ`` (used by tests).
        require: Raise :class:`ConfigError` when required values are absent.
    """
    if environ is None:
        load_env()
        env = dict(os.environ)
    else:
        env = dict(environ)

    if require:
        missing = missing_required(env)
        if missing:
            raise ConfigError(
                "Missing or placeholder configuration: "
                + ", ".join(missing)
                + f". Copy .env.example to .env and fill it in ({ENV_PATH})."
            )

    raw_port = _clean(env.get("FALKORDB_PORT")) or "6379"
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise ConfigError(f"FALKORDB_PORT must be an integer, got {raw_port!r}") from exc

    eval_enabled = _truthy(env.get("ENABLE_EVAL_POLICIES"))
    policy_name = resolve_traversal_policy_name(
        _clean(env.get("TRAVERSAL_POLICY")), eval_enabled
    )

    raw_dim = _clean(env.get("EMBEDDING_DIMENSION")) or "256"
    try:
        dimension = int(raw_dim)
    except ValueError as exc:
        raise ConfigError(
            f"EMBEDDING_DIMENSION must be an integer, got {raw_dim!r}"
        ) from exc

    return AppConfig(
        falkordb_host=_clean(env.get("FALKORDB_HOST")) or "localhost",
        falkordb_port=port,
        falkordb_username=_clean(env.get("FALKORDB_USERNAME")) or None,
        falkordb_password=_clean(env.get("FALKORDB_PASSWORD")) or None,
        falkordb_graph_name=_clean(env.get("FALKORDB_GRAPH_NAME"))
        or "CompanyBrainSmokeTest",
        falkordb_benchmark_graph_name=_clean(
            env.get("FALKORDB_BENCHMARK_GRAPH_NAME")
        )
        or "CompanyBrainBenchmark",
        llm_provider=_clean(env.get("LLM_PROVIDER")),
        llm_model=_clean(env.get("LLM_MODEL")),
        embedding_provider=_clean(env.get("EMBEDDING_PROVIDER")),
        embedding_model=_clean(env.get("EMBEDDING_MODEL")),
        llm_api_key=_clean(env.get("GEMINI_API_KEY")),
        embedding_dimension=dimension,
        app_env=_clean(env.get("APP_ENV")) or "development",
        log_level=_clean(env.get("LOG_LEVEL")) or "INFO",
        traversal_policy=policy_name,
        enable_eval_policies=eval_enabled,
    )
