"""Check evaluation, especially the difference between failing and not knowing."""

from datetime import datetime, timedelta, timezone

import pytest

from monitoring.checks import (
    EXPECTED_ASSERTIONS,
    REGISTRY_GRACE,
    Observation,
    evaluate_data_release,
    evaluate_package_health,
    evaluate_registry_divergence,
)
from monitoring.model import Status

NOW = datetime(2026, 9, 21, 12, 0, tzinfo=timezone.utc)


def all_ok():
    return [Observation(name, True) for name in EXPECTED_ASSERTIONS]


# ---------------------------------------------------------------------------
# Package health
# ---------------------------------------------------------------------------


def test_all_assertions_holding_is_a_pass():
    assert evaluate_package_health(all_ok()).status is Status.PASS


def test_a_failed_assertion_fails():
    obs = all_ok()
    obs[1] = Observation(obs[1].name, False, "got False")
    result = evaluate_package_health(obs)
    assert result.status is Status.FAIL
    assert "got False" in result.detail


def test_a_check_that_did_not_run_is_unknown_not_pass():
    assert evaluate_package_health(None).status is Status.UNKNOWN


def test_partial_results_are_unknown_not_pass():
    """A run that skipped assertions cannot establish health."""
    result = evaluate_package_health(all_ok()[:1])
    assert result.status is Status.UNKNOWN
    assert "did not run" in result.detail


def test_empty_results_are_unknown_not_pass():
    assert evaluate_package_health([]).status is Status.UNKNOWN


# ---------------------------------------------------------------------------
# Registry divergence
# ---------------------------------------------------------------------------


def test_matching_versions_pass():
    result = evaluate_registry_divergence(
        "0.6.0",
        "0.6.0",
        registry_package_version="0.6.0",
        pypi_published_at=NOW,
        now=NOW,
    )
    assert result.status is Status.PASS


def test_divergence_within_the_grace_period_is_unknown_not_pass():
    """Grace suppresses a new alert; it must not assert recovery."""
    result = evaluate_registry_divergence(
        "0.5.0",
        "0.6.0",
        registry_package_version="0.5.0",
        pypi_published_at=NOW - timedelta(hours=2),
        now=NOW,
    )
    assert result.status is Status.UNKNOWN
    assert "grace" in result.summary


def test_divergence_beyond_the_grace_period_fails():
    result = evaluate_registry_divergence(
        "0.5.0",
        "0.6.0",
        registry_package_version="0.5.0",
        pypi_published_at=NOW - REGISTRY_GRACE - timedelta(hours=1),
        now=NOW,
    )
    assert result.status is Status.FAIL


def test_long_standing_divergence_fails():
    """The condition this monitor exists to catch: a year-stale listing."""
    result = evaluate_registry_divergence(
        "0.2.0",
        "0.6.0",
        registry_package_version="0.2.0",
        pypi_published_at=NOW - timedelta(days=365),
        now=NOW,
    )
    assert result.status is Status.FAIL
    assert "0.2.0" in result.summary


def test_unknown_publication_time_does_not_grant_grace():
    result = evaluate_registry_divergence(
        "0.5.0",
        "0.6.0",
        registry_package_version="0.5.0",
        pypi_published_at=None,
        now=NOW,
    )
    assert result.status is Status.FAIL


def test_a_failed_lookup_is_unknown_not_pass():
    assert (
        evaluate_registry_divergence(
            None, "0.6.0", pypi_published_at=NOW, now=NOW
        ).status
        is Status.UNKNOWN
    )
    assert (
        evaluate_registry_divergence(
            "0.6.0", None, pypi_published_at=NOW, now=NOW
        ).status
        is Status.UNKNOWN
    )


def test_unknown_carries_the_failure_reason():
    """An UNKNOWN without a reason is untriageable."""
    result = evaluate_package_health(None, reason="probe exited 1: boom")
    assert result.status is Status.UNKNOWN
    assert "boom" in result.detail

    divergence = evaluate_registry_divergence(
        None, "0.6.0", pypi_published_at=NOW, now=NOW, reason="registry 503"
    )
    assert divergence.status is Status.UNKNOWN
    assert "503" in divergence.detail


def test_grace_cannot_close_an_unrelated_standing_divergence():
    """A new release must not close an issue tracking a year-stale listing."""
    from monitoring.model import ActionKind, IssueSnapshot
    from monitoring.policy import decide

    result = evaluate_registry_divergence(
        "0.2.0",
        "0.7.0",
        registry_package_version="0.2.0",
        pypi_published_at=NOW - timedelta(minutes=5),
        now=NOW,
    )
    assert "grace" in result.summary
    standing = IssueSnapshot(
        number=3,
        state="open",
        first_failure_at=NOW - timedelta(days=300),
        consecutive_failures=300,
        acknowledged=False,
        reminded=True,
    )
    assert decide(result, standing, now=NOW).kind is not ActionKind.CLOSE


def test_observed_failure_outranks_assertions_that_never_ran():
    """A known failure must not be hidden by later unavailability."""
    observations = [Observation(EXPECTED_ASSERTIONS[0], False, "tool error")]
    result = evaluate_package_health(observations)
    assert result.status is Status.FAIL
    assert "did not run" in result.detail


def test_registry_package_reference_is_compared():
    """A manifest labelled 0.6.0 that points at PyPI 0.2.0 is divergence."""
    result = evaluate_registry_divergence(
        "0.6.0",
        "0.6.0",
        registry_package_version="0.2.0",
        pypi_published_at=NOW - timedelta(days=30),
        now=NOW,
    )
    assert result.status is Status.FAIL
    assert "0.2.0" in result.summary


def test_absent_package_metadata_cannot_establish_recovery():
    """An empty packages array must not read as a matching listing."""
    result = evaluate_registry_divergence(
        "0.6.0",
        "0.6.0",
        registry_package_version=None,
        pypi_published_at=NOW - timedelta(days=30),
        now=NOW,
    )
    assert result.status is Status.UNKNOWN


def test_absent_package_metadata_does_not_close_a_standing_issue():
    from monitoring.model import ActionKind, IssueSnapshot
    from monitoring.policy import decide

    result = evaluate_registry_divergence(
        "0.6.0",
        "0.6.0",
        registry_package_version=None,
        pypi_published_at=NOW - timedelta(days=30),
        now=NOW,
    )
    standing = IssueSnapshot(
        number=4,
        state="open",
        first_failure_at=NOW - timedelta(days=200),
        consecutive_failures=200,
        acknowledged=False,
        reminded=True,
    )
    assert decide(result, standing, now=NOW).kind is not ActionKind.CLOSE


# ---------------------------------------------------------------------------
# data-release: a new Open Targets release prompts the refresh steps
# ---------------------------------------------------------------------------


def test_data_release_passes_when_the_snapshot_is_current():
    result = evaluate_data_release("26.12", "26.12")
    assert result.condition == "data-release"
    assert result.status is Status.PASS


@pytest.mark.parametrize("live", ["27.03", "27.3", "27.12", "100.01"])
def test_data_release_fails_when_a_newer_release_is_live(live):
    result = evaluate_data_release(live, "26.12")
    assert result.status is Status.FAIL
    assert live in result.summary and "26.12" in result.summary
    assert "AGENTS.md" in result.detail


@pytest.mark.parametrize("live, snapshot", [("27.3", "27.03"), ("27.03", "27.3"), ("026.12", "26.12")])
def test_data_release_compares_numbers_not_spellings(live, snapshot):
    assert evaluate_data_release(live, snapshot).status is Status.PASS


@pytest.mark.parametrize("live", ["26.09", "25.12", "26.9"])
def test_an_older_live_release_is_not_a_new_release(live):
    """A rollback, or a snapshot taken ahead of the API, is nothing to refresh for."""
    result = evaluate_data_release(live, "26.12")
    assert result.status is Status.PASS
    assert "older than the snapshot's 26.12" in result.summary
    assert "refresh" not in result.detail


@pytest.mark.parametrize(
    "live, snapshot",
    [
        ("latest", "26.12"),
        ("26.12", "26"),
        ("26.x", "26.12"),
        ("26.12.1", "26.12"),
        ("-26.12", "26.12"),
        # Not calendar months: 26.00 would close an alert and 26.13 open one.
        ("26.00", "26.12"),
        ("26.13", "26.12"),
        ("27.03", "26.0"),
        ("27.03", "26.13"),
    ],
)
def test_a_release_that_is_not_a_year_and_a_calendar_month_is_unknown(live, snapshot):
    result = evaluate_data_release(live, snapshot)
    assert result.status is Status.UNKNOWN
    assert "is not a year.month release" in result.detail


@pytest.mark.parametrize(
    "live, snapshot, expected",
    [(None, "26.12", "live API"), ("27.03", None, "schema snapshot")],
)
def test_data_release_is_unknown_when_either_side_cannot_be_read(live, snapshot, expected):
    """A failed lookup is not a new release; it must not open an issue."""
    result = evaluate_data_release(live, snapshot)
    assert result.status is Status.UNKNOWN
    assert expected in result.detail

    result = evaluate_data_release(live, snapshot, reason="lookup failed: timeout")
    assert result.detail == "lookup failed: timeout"


def test_snapshot_release_is_read_from_the_committed_schema_and_matches_the_sizes():
    import json

    from monitoring import cli

    from .conftest import REPO_ROOT

    release, reason = cli.read_snapshot_release()
    assert reason is None
    recorded = json.loads((REPO_ROOT / "tests/fixtures/response_sizes.json").read_text())
    # Both files are refreshed for the same data release.
    assert release == recorded["release"]


def test_snapshot_release_reports_a_header_without_a_release(tmp_path, monkeypatch):
    from monitoring import cli

    snapshot = tmp_path / "schema.graphql"
    snapshot.write_text("type Query { meta: String }\n")
    monkeypatch.setattr(cli, "SCHEMA_SNAPSHOT", snapshot)
    release, reason = cli.read_snapshot_release()
    assert release is None and "names no data release" in reason

    monkeypatch.setattr(cli, "SCHEMA_SNAPSHOT", tmp_path / "missing.graphql")
    release, reason = cli.read_snapshot_release()
    assert release is None and "unreadable" in reason


@pytest.mark.parametrize("token", ["26.12.1", "26.12,", "26.12-rc1", "v26.12"])
def test_a_malformed_snapshot_release_cannot_close_an_alert(tmp_path, monkeypatch, token):
    """Reading 26.12 out of 26.12.1 would match the live release and pass."""
    from monitoring import cli

    snapshot = tmp_path / "schema.graphql"
    snapshot.write_text(f"# Open Targets Platform API 26.12.0, data {token}\ntype Query\n")
    monkeypatch.setattr(cli, "SCHEMA_SNAPSHOT", snapshot)

    release, reason = cli.read_snapshot_release()
    assert (release, reason) == (token, None)
    result = evaluate_data_release("26.12", release)
    assert result.status is Status.UNKNOWN
    assert repr(token) in result.detail


def test_live_release_is_read_from_the_api_and_failures_carry_a_reason(monkeypatch):
    import io

    from monitoring import cli

    monkeypatch.setattr(
        cli.urllib.request,
        "urlopen",
        lambda request, timeout: io.BytesIO(
            b'{"data": {"meta": {"dataVersion": {"year": "27", "month": "03"}}}}'
        ),
    )
    assert cli.fetch_live_release() == ("27.03", None)

    def unreachable(request, timeout):
        raise OSError("network down")

    monkeypatch.setattr(cli.urllib.request, "urlopen", unreachable)
    release, reason = cli.fetch_live_release()
    assert release is None and "OSError: network down" in reason
