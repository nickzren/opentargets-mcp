"""Offline contract tests for the DepMap essentiality summary.

The full response is one row per tissue with every cell-line screen inside it:
about 327 KB for any gene (29 tissues, 1,464 screens in Open Targets 26.12),
too large for an agent to read. The default is therefore a per-tissue summary,
and the screens are returned only on request.
"""

import json

import pytest

from opentargets_mcp.exceptions import ValidationError
from opentargets_mcp.tools.target import TargetApi

ENSEMBL_ID = "ENSG00000157764"


def _screen(n, effect):
    return {
        "depmapId": f"ACH-{n:06d}",
        "cellLineName": f"LINE-{n}",
        "diseaseCellLineId": None,
        "diseaseFromSource": "Melanoma",
        "geneEffect": effect,
        "expression": 4.5,
        "mutation": None,
    }


def _upstream(rows):
    return {
        "target": {
            "id": ENSEMBL_ID,
            "approvedSymbol": "BRAF",
            "isEssential": False,
            "depMapEssentiality": {"count": len(rows), "rows": rows},
        }
    }


def _tissues():
    return [
        {
            "tissueId": "UBERON_0002097",
            "tissueName": "skin",
            "screens": [_screen(1, -2.5), _screen(2, -1.0), _screen(3, -0.2), _screen(4, 0.1)],
        },
        {"tissueId": "UBERON_0002048", "tissueName": "lung", "screens": [_screen(5, 0.25)]},
        {"tissueId": None, "tissueName": "other", "screens": [_screen(6, None)]},
    ]


class _Client:
    def __init__(self, response):
        self.response = response
        self.variables = None

    async def _query(self, _query, variables=None):
        self.variables = variables
        return self.response


async def _call(rows=None, **kwargs):
    client = _Client(_upstream(_tissues() if rows is None else rows))
    result = await TargetApi().get_target_depmap_essentiality(client, ENSEMBL_ID, **kwargs)
    return client, result["target"]["depMapEssentiality"]


@pytest.mark.asyncio
async def test_default_is_a_per_tissue_summary_without_screens():
    client, essentiality = await _call()

    assert client.variables["includeScreens"] is False
    assert essentiality["count"] == 3
    assert essentiality["rows"][0] == {
        "tissueId": "UBERON_0002097",
        "tissueName": "skin",
        "screenCount": 4,
        "scoredScreenCount": 4,
        # -1 itself counts: it is the pan-essential median.
        "screensAtOrBelowMinus1": 2,
        "minGeneEffect": -2.5,
        "medianGeneEffect": -0.6,
        "maxGeneEffect": 0.1,
    }
    assert (
        essentiality["screenCount"],
        essentiality["scoredScreenCount"],
        essentiality["screensAtOrBelowMinus1"],
    ) == (6, 5, 2)


@pytest.mark.asyncio
async def test_tissue_without_gene_effect_values_has_null_statistics_not_zero():
    _client, essentiality = await _call()

    other = essentiality["rows"][2]
    assert other["screenCount"] == 1
    assert other["scoredScreenCount"] == 0
    assert other["screensAtOrBelowMinus1"] == 0
    assert (other["minGeneEffect"], other["medianGeneEffect"], other["maxGeneEffect"]) == (
        None,
        None,
        None,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "effects, scored",
    [([-1, 0, 1, None, None], 3), ([-1, 0, 0, 0, 1], 5)],
)
async def test_scored_screen_count_tells_unscored_screens_from_neutral_ones(effects, scored):
    """Both tissues have 5 screens, 1 at or below -1, median 0: only the denominator differs."""
    rows = [
        {
            "tissueId": "UBERON_1",
            "tissueName": "lung",
            "screens": [_screen(n, effect) for n, effect in enumerate(effects)],
        }
    ]
    _client, essentiality = await _call(rows)

    (row,) = essentiality["rows"]
    assert (row["screenCount"], row["screensAtOrBelowMinus1"]) == (5, 1)
    assert (row["minGeneEffect"], row["medianGeneEffect"], row["maxGeneEffect"]) == (-1, 0, 1)
    assert row["scoredScreenCount"] == essentiality["scoredScreenCount"] == scored


@pytest.mark.asyncio
async def test_include_screens_keeps_the_previous_row_shape():
    client, essentiality = await _call(include_screens=True)

    assert client.variables["includeScreens"] is True
    skin = essentiality["rows"][0]
    assert skin["screens"] == _tissues()[0]["screens"]
    assert skin["screenCount"] == 4


@pytest.mark.asyncio
@pytest.mark.parametrize("tissues", [["Lung"], ["uberon_0002048"], ["lung", "LUNG"]])
async def test_tissues_match_name_or_id_ignoring_case(tissues):
    _client, essentiality = await _call(tissues=tissues)

    assert [row["tissueName"] for row in essentiality["rows"]] == ["lung"]
    # count stays the number of tissues with screens; the totals cover the rows returned.
    assert essentiality["count"] == 3
    assert essentiality["screenCount"] == 1


@pytest.mark.asyncio
async def test_unknown_tissue_is_rejected_with_the_available_ones():
    with pytest.raises(ValidationError, match="Unknown tissue: liver. .*lung, other, skin"):
        await _call(tissues=["lung", "liver"])


@pytest.mark.asyncio
async def test_unknown_tissue_error_lists_an_id_for_a_tissue_without_a_name():
    """Every listed tissue must be a value the caller can pass back."""
    rows = [
        {"tissueId": "UBERON_0002048", "tissueName": None, "screens": [_screen(1, 0.1)]},
        {"tissueId": None, "tissueName": "other", "screens": [_screen(2, 0.2)]},
    ]
    with pytest.raises(ValidationError, match=r"screens in: UBERON_0002048, other$"):
        await _call(rows, tissues=["liver"])

    _client, essentiality = await _call(rows, tissues=["uberon_0002048"])
    assert [row["tissueId"] for row in essentiality["rows"]] == ["UBERON_0002048"]


@pytest.mark.asyncio
async def test_tissue_filter_on_a_target_without_screens_says_so():
    with pytest.raises(ValidationError, match=r"Unknown tissue: lung\. This target has no DepMap screens\.$"):
        await _call([], tissues=["lung"])


@pytest.mark.asyncio
async def test_tissue_filter_on_unlabelled_screens_does_not_claim_there_are_none():
    """Screens without a tissue name or ID exist; they are just not addressable by tissue."""
    rows = [{"tissueId": None, "tissueName": None, "screens": [_screen(1, -1.5)]}]

    _client, essentiality = await _call(rows)
    assert essentiality["scoredScreenCount"] == 1

    with pytest.raises(ValidationError, match="no tissue label; omit `tissues` to retrieve them"):
        await _call(rows, tissues=["lung"])


@pytest.mark.asyncio
async def test_a_missing_tissue_id_does_not_match_the_word_none():
    with pytest.raises(ValidationError, match="Unknown tissue: none"):
        await _call(tissues=["none"])


@pytest.mark.asyncio
async def test_unknown_target_stays_null():
    client = _Client({"target": None})
    assert await TargetApi().get_target_depmap_essentiality(client, "ENSG0") == {"target": None}


@pytest.mark.asyncio
async def test_summary_stays_within_the_compact_budget():
    """A fixed fixture the size of the live data: 29 tissues and 1,464 screens."""
    rows = [
        {
            "tissueId": f"UBERON_{tissue:07d}",
            "tissueName": f"tissue with a fairly long name {tissue}",
            "screens": [_screen(tissue * 100 + n, -0.123456789 * n) for n in range(51)],
        }
        for tissue in range(29)
    ]
    full = _upstream(rows)
    assert len(json.dumps(full)) > 250_000

    client = _Client(full)
    summary = await TargetApi().get_target_depmap_essentiality(client, ENSEMBL_ID)

    assert len(json.dumps(summary)) < 10_000
