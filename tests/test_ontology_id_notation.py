"""Colon-form ontology identifiers must resolve like underscore form.

Open Targets 26.06 search accepts `MONDO:0004979`, but `mapIds` — which the
resolver uses — returns no hits for it, so colon input raised ValidationError
while the equivalent underscore input worked.
"""

import pytest

from opentargets_mcp.resolver import resolve_param, resolve_params


class _NoQueryClient:
    """Fails loudly if resolution falls through to the network."""

    async def _query(self, *_args, **_kwargs):  # pragma: no cover - must not run
        raise AssertionError("a recognized identifier should not need resolving")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "value, expected",
    [
        ("MONDO:0004979", "MONDO_0004979"),
        ("EFO:0000270", "EFO_0000270"),
        ("HP:0001250", "HP_0001250"),
        ("DOID:9352", "DOID_9352"),
        ("Orphanet:558", "Orphanet_558"),
        ("OTAR:0000018", "OTAR_0000018"),
        ("mondo:0004979", "MONDO_0004979"),
        ("MONDO_0004979", "MONDO_0004979"),
    ],
)
async def test_colon_form_disease_ids_are_accepted(value, expected):
    assert await resolve_param(_NoQueryClient(), "efo_id", value) == expected


@pytest.mark.asyncio
async def test_colon_and_underscore_forms_agree():
    colon = await resolve_param(_NoQueryClient(), "efo_id", "MONDO:0004979")
    underscore = await resolve_param(_NoQueryClient(), "efo_id", "MONDO_0004979")
    assert colon == underscore


@pytest.mark.asyncio
async def test_batches_normalize_each_term():
    result = await resolve_param(
        _NoQueryClient(), "efo_ids", ["MONDO:0004979", "MONDO_0005105"]
    )
    assert result == ["MONDO_0004979", "MONDO_0005105"]


@pytest.mark.asyncio
async def test_resolve_params_normalizes_disease_batches():
    resolved = await resolve_params(
        _NoQueryClient(), {"disease_ids": ["MONDO:0004979"], "size": 5}
    )
    assert resolved == {"disease_ids": ["MONDO_0004979"], "size": 5}


@pytest.mark.asyncio
async def test_variant_colon_notation_is_normalized_locally():
    """Open Targets variant IDs use underscores; `mapIds` misses the colon form."""
    value = "chr1:154453788:C:T"
    assert await resolve_param(_NoQueryClient(), "variant_id", value) == "1_154453788_C_T"


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["1-154453788-C-T", "chr1-154453788-c-t"])
async def test_variant_hyphen_notation_is_normalized_locally(value):
    """gnomAD writes variants with hyphens; `mapIds` does not resolve that form."""
    assert await resolve_param(_NoQueryClient(), "variant_id", value) == "1_154453788_C_T"


@pytest.mark.asyncio
async def test_hyphenated_names_are_not_mistaken_for_variants():
    captured = {}

    class _RecordingClient:
        async def _query(self, _query, variables=None):
            captured.update(variables or {})
            return {
                "mapIds": {
                    "mappings": [
                        {"term": "non-small cell lung carcinoma", "hits": [{"id": "MONDO_0005233", "score": 1.0}]}
                    ]
                }
            }

    result = await resolve_param(_RecordingClient(), "efo_id", "non-small cell lung carcinoma")
    assert captured["queryTerms"] == ["non-small cell lung carcinoma"]
    assert result == "MONDO_0005233"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "study_id",
    [
        "qts000001_qtd000008_alasoo_2018_tx_macrophage_ifng_enst00000344086",
        "UKB_PPP_EUR_ANGPTL3_Q9Y5C1_OID20407_v1",
        "GCST000189_23",
        "FINNGEN_MULTIOME_V1_ge_l1_Mono_ENSG00000160712",
    ],
)
async def test_study_ids_from_open_targets_26_12_need_no_lookup(study_id):
    """Each used to cost a `mapIds` request before the tool's own query."""
    assert await resolve_param(_NoQueryClient(), "study_id", study_id) == study_id


@pytest.mark.asyncio
async def test_unknown_prefix_is_not_rewritten():
    """An unrecognized prefix must still go through normal resolution."""
    captured = {}

    class _RecordingClient:
        async def _query(self, _query, variables=None):
            captured.update(variables or {})
            return {
                "mapIds": {
                    "mappings": [
                        {
                            "term": "NOTANONTOLOGY:123",
                            "hits": [{"id": "MONDO_9999999", "score": 1.0}],
                        }
                    ]
                }
            }

    result = await resolve_param(_RecordingClient(), "efo_id", "NOTANONTOLOGY:123")
    assert captured["queryTerms"] == ["NOTANONTOLOGY:123"]
    assert result == "MONDO_9999999"
