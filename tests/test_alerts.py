"""Failure alerts: Telegram and Discord are sent independently to whichever is configured."""

import datetime
import logging
from types import SimpleNamespace

import pytest

from vcenter_sync_plugin import runner
from vcenter_sync_plugin.choices import SyncJobStatusChoices


class FakeResponse:
    def __init__(self, status_code=200, text=""):
        self.status_code = status_code
        self.text = text


class FakePost:
    """Records requests.post calls; responses or exceptions are chosen per URL host."""

    def __init__(self, telegram=200, discord=200):
        self.outcomes = {"api.telegram.org": telegram, "discord.com": discord}
        self.calls = []

    def __call__(self, url, **kwargs):
        self.calls.append(SimpleNamespace(url=url, **kwargs))
        outcome = next(v for host, v in self.outcomes.items() if host in url)
        if isinstance(outcome, Exception):
            raise outcome
        return FakeResponse(outcome, "error body")

    def to(self, host):
        return [c for c in self.calls if host in c.url]


def make_settings(telegram=True, discord=True):
    return SimpleNamespace(
        telegram_bot_token="tg-secret-token" if telegram else "",
        telegram_chat_id="-100123" if telegram else "",
        discord_bot_token="dc-secret-token" if discord else "",
        discord_channel_id="1234567890" if discord else "",
    )


def make_job(status=SyncJobStatusChoices.FAILED, error="", summary=None):
    return SimpleNamespace(
        pk=42, status=status, error=error, summary=summary or {}, servers=["vc1", "vc2"],
        end_time=datetime.datetime(2026, 12, 9, 6, 0, tzinfo=datetime.timezone.utc),
        get_trigger_display=lambda: "排程",
    )


@pytest.fixture
def post(monkeypatch):
    fake = FakePost()
    monkeypatch.setattr("requests.post", fake)
    # timezone.localtime() needs Django settings; the alert only formats the time.
    monkeypatch.setattr(runner.timezone, "localtime", lambda value: value)
    return fake


def test_no_channel_configured_sends_nothing(post):
    assert runner.send_failure_alert(make_settings(telegram=False, discord=False), make_job()) is None
    assert post.calls == []


def test_channel_needs_token_and_id():
    settings = make_settings()
    settings.discord_channel_id = ""
    assert runner.alert_channels(settings) == ["Telegram"]
    assert runner.alert_channels(make_settings()) == ["Telegram", "Discord"]


@pytest.mark.parametrize("telegram,discord", [(True, False), (False, True), (True, True)])
def test_only_configured_channels_are_used(post, telegram, discord):
    assert runner.send_failure_alert(make_settings(telegram, discord), make_job()) is True
    assert len(post.to("api.telegram.org")) == int(telegram)
    assert len(post.to("discord.com")) == int(discord)


def test_discord_request(post):
    runner.send_failure_alert(make_settings(telegram=False), make_job(error="engine exited 1"))

    call = post.to("discord.com")[0]
    assert call.url == "https://discord.com/api/v10/channels/1234567890/messages"
    assert call.headers == {"Authorization": "Bot dc-secret-token"}
    embed = call.json["embeds"][0]
    assert embed["title"] == "🔴 vCenter 同步失敗"
    assert embed["color"] == 0xED4245
    assert "#42（排程）" in embed["description"]
    assert "vc1, vc2" in embed["description"]
    assert "engine exited 1" in embed["description"]


def test_discord_errors_are_orange_and_listed(post):
    job = make_job(
        status=SyncJobStatusChoices.PARTIAL,
        summary={"errors": 2, "error_messages": ["vm *web_01* failed", "host down"]},
    )
    runner.send_failure_alert(make_settings(telegram=False), job)

    embed = post.to("discord.com")[0].json["embeds"][0]
    assert embed["title"] == "🟠 vCenter 同步有錯誤"
    assert embed["color"] == 0xF5A623
    assert "錯誤 2 筆" in embed["description"]
    # Markdown characters in error text are escaped so they show literally.
    assert r"vm \*web\_01\* failed" in embed["description"]


def test_telegram_message_is_html_escaped(post):
    runner.send_failure_alert(make_settings(discord=False), make_job(error="<bad> & co"))

    text = post.to("api.telegram.org")[0].data["text"]
    assert text.startswith("<b>🔴 vCenter 同步失敗</b>\n\n")
    assert "&lt;bad&gt; &amp; co" in text


def test_one_channel_failing_does_not_block_the_other(post):
    post.outcomes["api.telegram.org"] = ConnectionError("boom")
    assert runner.send_failure_alert(make_settings(), make_job()) is False
    assert len(post.to("discord.com")) == 1


def test_discord_http_error_returns_false(post):
    post.outcomes["discord.com"] = 403
    assert runner.send_failure_alert(make_settings(telegram=False), make_job()) is False


def test_telegram_token_not_logged_on_exception(post, caplog):
    post.outcomes["api.telegram.org"] = ConnectionError(
        "HTTPSConnectionPool: /bottg-secret-token/sendMessage")
    with caplog.at_level(logging.WARNING):
        runner.send_failure_alert(make_settings(discord=False), make_job())
    assert "tg-secret-token" not in caplog.text
    assert "ConnectionError" in caplog.text


def test_long_discord_description_is_truncated(post):
    job = make_job(summary={"errors": 1, "error_messages": ["x" * 200] * 5}, error="y" * 300)
    runner.send_failure_alert(make_settings(telegram=False), job)
    assert len(post.to("discord.com")[0].json["embeds"][0]["description"]) <= 4096
