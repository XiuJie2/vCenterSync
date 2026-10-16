import datetime
import importlib.util
import json
import sys
from types import SimpleNamespace

import pytest

from vcenter_sync_plugin import runner
from vcenter_sync_plugin.runner import ConfigurationError, build_environment, redact, summarize


class FakeServer(SimpleNamespace):
    def parsed_extra_options(self):
        options = {}
        for raw in (self.extra_options or "").splitlines():
            line = raw.strip()
            if line and not line.startswith(("#", ";")) and "=" in line:
                key, value = line.split("=", 1)
                options[key.strip().lower()] = value.strip()
        return options


def make_settings(**overrides):
    values = dict(
        netbox_url="https://netbox", netbox_token="nb-token", netbox_validate_tls=False,
        prune_enabled=False, prune_delay_in_days=30, cache_directory="/tmp/cache",
        primary_tag="vCenter", cpu_cores_as_int=True,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def make_server(name="vc1", **overrides):
    values = dict(
        name=name, host="vcenter", port=443, username="admin", password="vc-pass",
        validate_tls=False, permitted_subnets="10.0.0.0/8", host_role="ESXI",
        host_name_template="esxi{last_octet}", site=SimpleNamespace(name="Main"), extra_options="",
    )
    values.update(overrides)
    return FakeServer(**values)


def test_environment_for_one_server():
    env, secrets = build_environment(make_settings(), [make_server()], base_env={"PATH": "/bin", "NBS_OLD": "x"})
    assert env["PATH"] == "/bin"
    assert "NBS_OLD" not in env
    assert env["NBS_NETBOX_HOST_FQDN"] == "netbox"
    assert env["NBS_NETBOX_DISABLE_TLS"] == "false"
    assert env["NBS_SOURCE_1_NAME"] == "vc1"
    assert env["NBS_SOURCE_1_HOST_ROLE_RELATION"] == ".* = ESXI"
    assert json.loads(env["NBS_PLUGIN_DEFAULT_SITES"]) == {"vc1": "Main"}
    assert json.loads(env["NBS_PLUGIN_HOST_NAME_TEMPLATES"]) == {"vc1": "esxi{last_octet}"}
    assert env["NBS_PLUGIN_NO_SOURCE_TAG"] == "1"
    assert set(secrets) == {"nb-token", "vc-pass"}


def test_environment_url_port_and_http():
    env, _ = build_environment(make_settings(netbox_url="http://nb.local:8001"), [make_server()], base_env={})
    assert env["NBS_NETBOX_HOST_FQDN"] == "nb.local"
    assert env["NBS_NETBOX_PORT"] == "8001"
    assert env["NBS_NETBOX_DISABLE_TLS"] == "true"


def test_extra_options_override_but_not_identity():
    server = make_server(extra_options="# comment\ncluster_exclude_filter = Test.*\nname = other\nHOST_ROLE_RELATION = .* = Host")
    env, _ = build_environment(make_settings(), [server], base_env={})
    assert env["NBS_SOURCE_1_CLUSTER_EXCLUDE_FILTER"] == "Test.*"
    assert env["NBS_SOURCE_1_HOST_ROLE_RELATION"] == ".* = Host"
    assert env["NBS_SOURCE_1_NAME"] == "vc1"


def test_bad_extra_option_name():
    with pytest.raises(ConfigurationError):
        build_environment(make_settings(), [make_server(extra_options="bad-name = 1")], base_env={})


def test_missing_configuration():
    with pytest.raises(ConfigurationError):
        build_environment(make_settings(netbox_token=""), [make_server()], base_env={})
    with pytest.raises(ConfigurationError):
        build_environment(make_settings(), [], base_env={})


def test_summarize_counts_and_errors():
    log = "\n".join([
        "2026-01-01 00:00:00,000 - INFO: Creating new NetBox 'site' object 'x' with data: {}",
        "2026-01-01 00:00:00,000 - INFO: Updating NetBox 'vm' object 'a' with data: {}",
        "2026-01-01 00:00:00,000 - INFO: Deleting interface 'eth0'",
        "2026-01-01 00:00:00,000 - WARNING: something odd",
        "2026-01-01 00:00:00,000 - ERROR: NetBox returned: PATCH /api/x/ Bad Request",
        "Traceback (most recent call last):",
    ])
    summary = summarize(log)
    assert (summary["created"], summary["updated"], summary["deleted"]) == (1, 1, 1)
    assert summary["warnings"] == 1
    assert summary["errors"] == 1
    assert summary["error_messages"] == ["NetBox returned: PATCH /api/x/ Bad Request"]


def test_redact():
    assert redact("token=abc pass=xyz", ["abc", "xyz"]) == "token=******** pass=********"


def test_schedule_is_due():
    from vcenter_sync_plugin.management.commands.run_vcenter_scheduled_syncs import is_due

    now = datetime.datetime(2026, 1, 1, 12, 0)
    assert is_due("hourly", None, now)
    assert is_due("hourly", now - datetime.timedelta(minutes=57), now)
    assert not is_due("hourly", now - datetime.timedelta(minutes=30), now)
    assert not is_due("disabled", None, now)


@pytest.mark.skipif(importlib.util.find_spec("yaml") is None, reason="engine needs PyYAML")
def test_engine_env_parser_keeps_sources_apart(monkeypatch):
    """Two sources and options ending in _NAME must not get mixed up."""
    monkeypatch.syspath_prepend(str(runner.ENGINE_DIR))
    for key in list(sys.modules):
        if key == "module" or key.startswith("module."):
            monkeypatch.delitem(sys.modules, key)
    from module.config.parser import ConfigParser

    for key, value in {
        "NBS_SOURCE_1_NAME": "a", "NBS_SOURCE_1_HOST_FQDN": "va", "NBS_SOURCE_1_STRIP_HOST_DOMAIN_NAME": "true",
        "NBS_SOURCE_2_NAME": "b", "NBS_SOURCE_2_HOST_FQDN": "vb",
    }.items():
        monkeypatch.setenv(key, value)
    parser = ConfigParser.__new__(ConfigParser)
    parser.config_errors, parser.config_warnings = [], []
    sources = parser._parse_source_env_vars()["source"]
    assert sources == {
        "a": {"host_fqdn": "va", "strip_host_domain_name": "true"},
        "b": {"host_fqdn": "vb"},
    }
