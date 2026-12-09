"""Laden und Validieren der INI-Konfiguration (Server und Client).

Geheimnisse (Token, SMTP-Passwort, MQTT-Passwort) stehen NICHT in der INI-Datei,
sondern in Umgebungsvariablen. Die INI nennt nur den *Namen* der Variable (``*_env``).
"""

from __future__ import annotations

import configparser
import os
import socket
from collections.abc import Mapping
from dataclasses import dataclass, field

from monitor.common.models import Thresholds

_MISSING = object()


class ConfigError(Exception):
    """Konfiguration fehlt oder ist ungueltig."""


# ---------------------------------------------------------------- Hilfsfunktionen
def read_ini(path: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=(";", "#"))
    try:
        loaded = parser.read(path, encoding="utf-8")
    except configparser.Error as exc:
        raise ConfigError(f"cannot parse {path}: {exc}") from exc
    if not loaded:
        raise ConfigError(f"config file not found or not readable: {path}")
    return parser


def _get(parser, section, option, conv=str, default=_MISSING):
    if not parser.has_option(section, option):
        if default is _MISSING:
            raise ConfigError(f"missing option '{option}' in section [{section}]")
        return default
    raw = parser.get(section, option).strip()
    try:
        if conv is bool:
            return parser.getboolean(section, option)
        return conv(raw)
    except ValueError as exc:
        raise ConfigError(f"invalid value for '{option}' in [{section}]: {raw!r}") from exc


def _secret(env: Mapping[str, str], var_name: str, required: bool, what: str) -> str:
    value = env.get(var_name, "") if var_name else ""
    if required and not value:
        raise ConfigError(f"environment variable '{var_name}' ({what}) is not set")
    return value


def _positive(value: float, name: str) -> float:
    if value <= 0:
        raise ConfigError(f"'{name}' must be greater than 0")
    return value


# ---------------------------------------------------------------- Server
@dataclass(frozen=True)
class AlertConfig:
    enabled: bool = False
    smtp_host: str = ""
    smtp_port: int = 587
    security: str = "starttls"  # starttls | ssl | none
    user: str = ""
    password: str = ""
    sender: str = ""
    recipient: str = ""
    cooldown_seconds: float = 3600.0
    timeout_seconds: float = 10.0


@dataclass(frozen=True)
class ServerConfig:
    bind: str
    port: int
    token: str
    log_file: str
    heartbeat_timeout_seconds: float
    heartbeat_check_seconds: float
    thresholds: dict[str, Thresholds] = field(default_factory=dict)
    alert: AlertConfig = field(default_factory=AlertConfig)


def load_server_config(path: str, env: Mapping[str, str] | None = None) -> ServerConfig:
    env = os.environ if env is None else env
    p = read_ini(path)
    if not p.has_section("server"):
        raise ConfigError("missing section [server]")

    token = _secret(env, _get(p, "server", "token_env", str, "MONITOR_TOKEN"), True, "API token")

    thresholds: dict[str, Thresholds] = {}
    prefix = "thresholds."
    for section in p.sections():
        if not section.startswith(prefix):
            continue
        metric = section[len(prefix):]
        warning = _get(p, section, "warning", float)
        critical = _get(p, section, "critical", float)
        if warning >= critical:
            raise ConfigError(f"[{section}] warning ({warning}) must be below critical ({critical})")
        thresholds[metric] = Thresholds(warning, critical)
    if not thresholds:
        raise ConfigError("no [thresholds.<metric>] section defined")

    return ServerConfig(
        bind=_get(p, "server", "bind", str, "127.0.0.1"),
        port=_get(p, "server", "port", int, 8080),
        token=token,
        log_file=_get(p, "server", "log_file", str, ""),
        heartbeat_timeout_seconds=_positive(
            _get(p, "server", "heartbeat_timeout_seconds", float, 180.0), "heartbeat_timeout_seconds"
        ),
        heartbeat_check_seconds=_positive(
            _get(p, "server", "heartbeat_check_seconds", float, 30.0), "heartbeat_check_seconds"
        ),
        thresholds=thresholds,
        alert=_load_alert(p, env),
    )


def _load_alert(p, env) -> AlertConfig:
    if not p.has_section("alert"):
        return AlertConfig(enabled=False)
    enabled = _get(p, "alert", "enabled", bool, True)
    if not enabled:
        return AlertConfig(enabled=False)
    security = _get(p, "alert", "smtp_security", str, "starttls").lower()
    if security not in ("starttls", "ssl", "none"):
        raise ConfigError("smtp_security must be one of: starttls, ssl, none")
    user_var = _get(p, "alert", "smtp_user_env", str, "MONITOR_SMTP_USER")
    pass_var = _get(p, "alert", "smtp_password_env", str, "MONITOR_SMTP_PASSWORD")
    user = _secret(env, user_var, False, "SMTP user")
    password = _secret(env, pass_var, False, "SMTP password")
    if user and not password:
        raise ConfigError(f"environment variable '{pass_var}' (SMTP password) is not set")
    recipient = _get(p, "alert", "recipient", str)
    return AlertConfig(
        enabled=True,
        smtp_host=_get(p, "alert", "smtp_host", str),
        smtp_port=_get(p, "alert", "smtp_port", int, 587),
        security=security,
        user=user,
        password=password,
        sender=_get(p, "alert", "sender", str, recipient),
        recipient=recipient,
        cooldown_seconds=_positive(_get(p, "alert", "cooldown_minutes", float, 60.0), "cooldown_minutes")
        * 60,
        timeout_seconds=_positive(_get(p, "alert", "smtp_timeout_seconds", float, 10.0), "smtp_timeout_seconds"),
    )


# ---------------------------------------------------------------- Client
@dataclass(frozen=True)
class SensorConfig:
    type: str = "none"  # mqtt | simulated | none
    broker_host: str = "localhost"
    broker_port: int = 1883
    topic: str = ""
    availability_topic: str = ""
    username: str = ""
    password: str = ""
    max_age_seconds: float = 120.0


@dataclass(frozen=True)
class ClientConfig:
    host_name: str
    interval_seconds: float
    log_file: str
    server_url: str
    token: str
    timeout_seconds: float
    buffer_size: int
    max_backoff_seconds: float
    mountpoints: list[str]
    sensor: SensorConfig


def load_client_config(path: str, env: Mapping[str, str] | None = None) -> ClientConfig:
    env = os.environ if env is None else env
    p = read_ini(path)
    for section in ("server", "sensor"):
        if not p.has_section(section):
            raise ConfigError(f"missing section [{section}]")

    default_mount = "C:\\" if os.name == "nt" else "/"
    mounts = [m.strip() for m in _get(p, "disk", "mountpoints", str, default_mount).split(",")]
    mounts = [m for m in mounts if m]
    if not mounts:
        raise ConfigError("[disk] mountpoints must not be empty")

    buffer_size = _get(p, "server", "buffer_size", int, 500)
    if buffer_size < 1:
        raise ConfigError("'buffer_size' must be at least 1")

    return ClientConfig(
        host_name=_get(p, "client", "host_name", str, "") or socket.gethostname(),
        interval_seconds=_positive(_get(p, "client", "interval_seconds", float, 30.0), "interval_seconds"),
        log_file=_get(p, "client", "log_file", str, ""),
        server_url=_get(p, "server", "url", str),
        token=_secret(env, _get(p, "server", "token_env", str, "MONITOR_TOKEN"), True, "API token"),
        timeout_seconds=_positive(_get(p, "server", "timeout_seconds", float, 5.0), "timeout_seconds"),
        buffer_size=buffer_size,
        max_backoff_seconds=_positive(_get(p, "server", "max_backoff_seconds", float, 300.0), "max_backoff_seconds"),
        mountpoints=mounts,
        sensor=_load_sensor(p, env),
    )


def _load_sensor(p, env) -> SensorConfig:
    kind = _get(p, "sensor", "type", str, "none").lower()
    if kind not in ("mqtt", "simulated", "none"):
        raise ConfigError("[sensor] type must be one of: mqtt, simulated, none")
    if kind != "mqtt":
        return SensorConfig(type=kind)
    user_var = _get(p, "sensor", "username_env", str, "")
    pass_var = _get(p, "sensor", "password_env", str, "")
    return SensorConfig(
        type=kind,
        broker_host=_get(p, "sensor", "broker_host", str, "localhost"),
        broker_port=_get(p, "sensor", "broker_port", int, 1883),
        topic=_get(p, "sensor", "topic", str),
        availability_topic=_get(p, "sensor", "availability_topic", str, ""),
        username=_secret(env, user_var, bool(user_var), "MQTT user"),
        password=_secret(env, pass_var, bool(pass_var), "MQTT password"),
        max_age_seconds=_positive(_get(p, "sensor", "max_age_seconds", float, 120.0), "max_age_seconds"),
    )
