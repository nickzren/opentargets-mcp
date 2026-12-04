"""Utility functions for Open Targets MCP server."""
import difflib
import json
from functools import lru_cache
from importlib import resources
from typing import Any, Dict, Iterable, Optional

from .exceptions import ValidationError

MAX_PAGE_SIZE = 500


def filter_none_values(variables: Dict[str, Any]) -> Dict[str, Any]:
    """Remove None values from a dictionary.

    This is commonly used to filter GraphQL variables before sending queries,
    as None values should not be sent to the API.

    Args:
        variables: Dictionary that may contain None values

    Returns:
        New dictionary with None values removed

    Example:
        >>> filter_none_values({"a": 1, "b": None, "c": "test"})
        {"a": 1, "c": "test"}
    """
    return {k: v for k, v in variables.items() if v is not None}


def generate_cache_key(query: str, variables: Optional[Dict[str, Any]] = None) -> str:
    """Generate a cache key from a GraphQL query and variables.

    Uses JSON serialization to avoid collisions from special characters.

    Args:
        query: GraphQL query string
        variables: Optional dictionary of query variables

    Returns:
        Cache key string

    Example:
        >>> generate_cache_key("query { target }", {"id": "ENSG123"})
        "query { target }:{\"id\":\"ENSG123\"}"
    """
    if not variables:
        return query
    # Use JSON serialization with sorted keys for consistent, collision-free cache keys
    vars_str = json.dumps(variables, sort_keys=True, separators=(',', ':'))
    return f"{query}:{vars_str}"


def select_fields(payload: Any, fields: Optional[Iterable[str]] = None) -> Any:
    """Return a filtered payload containing only the requested field paths."""
    if not fields:
        return payload

    tree = _build_field_tree(fields)
    return _project_field_tree(payload, tree) if tree else payload


@lru_cache(maxsize=1)
def field_paths() -> Dict[str, frozenset[str]]:
    """Return, per tool, every `fields` path its response can contain.

    Generated from the tools themselves by `tests/test_field_paths.py`; never
    edit `field_paths.json` by hand.
    """
    text = resources.files(__package__).joinpath("field_paths.json").read_text()
    return {tool: frozenset(paths) for tool, paths in json.loads(text).items()}


def validate_field_paths(fields: Iterable[str], known: frozenset[str]) -> None:
    """Reject `fields` paths the tool can never return, naming valid ones.

    A path is checked against the shape of the tool's response, not against one
    result, so it stays valid when that result is null or an empty list.
    """
    problems = []
    for path in fields:
        parts = [part for part in path.split(".") if part]
        if not parts:
            # It would select nothing, and so return the whole response.
            roots = sorted(candidate for candidate in known if "." not in candidate)
            problems.append(f"Empty fields path '{path}': start from {', '.join(roots)}")
            continue
        if ".".join(parts) in known:
            continue
        # Report against the deepest part of the path that does exist.
        depth = len(parts) - 1
        while depth and ".".join(parts[:depth]) not in known:
            depth -= 1
        prefix = ".".join(parts[:depth]) + "." if depth else ""
        siblings = sorted(
            candidate
            for candidate in known
            if candidate.startswith(prefix) and candidate.count(".") == depth
        )
        # Compare the last segment only: the shared prefix would make every sibling look close.
        names = [sibling[len(prefix):] for sibling in siblings]
        close = difflib.get_close_matches(parts[depth], names, n=3)
        if close:
            hint = f"did you mean {', '.join(prefix + name for name in close)}?"
        elif not siblings:
            hint = f"{prefix[:-1]} has no subfields"
        else:
            more = f" (+{len(siblings) - 25} more)" if len(siblings) > 25 else ""
            hint = f"valid here: {', '.join(siblings[:25])}{more}"
        problems.append(f"Unknown fields path '{path}': {hint}")
    if problems:
        raise ValidationError(" ".join(problems))


def _build_field_tree(fields: Iterable[str]) -> dict[str, Any]:
    """Nest the requested paths; `None` marks a field that is kept whole."""
    tree: dict[str, Any] = {}
    for path in fields:
        parts = [part for part in path.split(".") if part]
        node = tree
        for part in parts[:-1]:
            child = node.setdefault(part, {})
            if child is None:
                # A parent asked for whole keeps everything, whatever the order.
                break
            node = child
        else:
            if parts:
                node[parts[-1]] = None
    return tree


def _project_field_tree(value: Any, spec: Optional[dict[str, Any]]) -> Any:
    if spec is None:
        return value
    if isinstance(value, list):
        return [_project_field_tree(item, spec) for item in value]
    if isinstance(value, dict):
        return {
            key: _project_field_tree(value[key], child)
            for key, child in spec.items()
            if key in value
        }
    return value


def promote_clinical_candidates(
    parent: Any,
    *,
    source_key: str = "drugAndClinicalCandidates",
    target_key: str = "knownDrugs",
) -> Any:
    """Move clinical candidates to the legacy known-drugs shape.

    Upstream orders and pages the rows, and `count` is its total.
    """
    if not isinstance(parent, dict):
        return parent

    candidates = parent.pop(source_key, None)
    if isinstance(candidates, dict):
        rows = candidates.get("rows")
        if isinstance(rows, list):
            candidates["rows"] = [normalize_clinical_candidate(row) for row in rows]
        parent[target_key] = candidates
    return parent


def build_literature_variables(
    entity_key: str,
    entity_id: str,
    *,
    additional_entity_ids: Optional[Iterable[str]] = None,
    start_year: Optional[int] = None,
    start_month: Optional[int] = None,
    end_year: Optional[int] = None,
    end_month: Optional[int] = None,
    page_index: int = 0,
    page_size: int = 25,
) -> Dict[str, Any]:
    """Build optional variables for literature occurrence queries."""
    return filter_none_values(
        {
            entity_key: entity_id,
            "additionalIds": additional_entity_ids,
            "startYear": start_year,
            "startMonth": start_month,
            "endYear": end_year,
            "endMonth": end_month,
            "pageIndex": page_index,
            "pageSize": page_size,
        }
    )


def flatten_mechanism_targets(
    rows: Any,
    *,
    copy_mechanism_fields: bool = False,
) -> list[dict[str, Any]]:
    """Return unique targets from mechanisms-of-action rows."""
    targets_by_id: dict[str, dict[str, Any]] = {}
    for mechanism in rows or []:
        if not isinstance(mechanism, dict):
            continue
        for target in mechanism.get("targets", []) or []:
            if not isinstance(target, dict) or not target.get("id"):
                continue
            if copy_mechanism_fields:
                target.setdefault(
                    "mechanismOfAction", mechanism.get("mechanismOfAction")
                )
                target.setdefault("actionType", mechanism.get("actionType"))
                target.setdefault("curation", mechanism.get("curation"))
            targets_by_id.setdefault(target["id"], target)
    return list(targets_by_id.values())


def linked_targets(
    mechanisms: Any,
    *,
    copy_mechanism_fields: bool = False,
) -> Optional[dict[str, Any]]:
    """Summarise a drug's mechanism targets as `{count, rows}`.

    Upstream returns null, not an empty list, for a drug with no recorded
    mechanism. That stays null: no record is not the same as zero targets.
    """
    if not isinstance(mechanisms, dict):
        return None
    targets = flatten_mechanism_targets(
        mechanisms.get("rows"), copy_mechanism_fields=copy_mechanism_fields
    )
    return {"count": len(targets), "rows": targets}


def clinical_stage_to_phase(stage: Any) -> int:
    """Convert Open Targets clinical stage strings to the legacy numeric phase."""
    if isinstance(stage, bool):
        return 0
    if isinstance(stage, int):
        return stage
    if not isinstance(stage, str):
        return 0

    normalized = stage.upper()
    stage_map = {
        "UNKNOWN": 0,
        "PHASE_0": 0,
        "PHASE_1": 1,
        "PHASE_1_2": 1,
        "PHASE_2": 2,
        "PHASE_2_3": 2,
        "PHASE_3": 3,
        "PHASE_4": 4,
        "APPROVAL": 4,
    }
    return stage_map.get(normalized, 0)


def add_legacy_drug_fields(drug: Any) -> Any:
    """Populate removed drug fields from the current Open Targets schema."""
    if not isinstance(drug, dict):
        return drug

    stage = drug.get("maximumClinicalStage")
    drug.setdefault("maximumClinicalTrialPhase", clinical_stage_to_phase(stage))
    # A Phase 4 trial is not an approval: upstream reports approval as its own stage.
    drug.setdefault("isApproved", stage == "APPROVAL")

    # Only a page of rows is evidence. Absent means the query never selected
    # the field and null means upstream had nothing to say; neither justifies
    # `False`. Nor does a partial page: it can show a warning, not rule one out.
    warnings = drug.get("drugWarnings")
    rows = warnings.get("rows") if isinstance(warnings, dict) else None
    if isinstance(rows, list):
        warning_text = " ".join(
            " ".join(str(item.get(key, "")) for key in ("warningType", "toxicityClass"))
            for item in rows
            if isinstance(item, dict)
        ).lower()
        complete = warnings.get("count", len(rows)) <= len(rows)
        for field, found in (
            ("hasBeenWithdrawn", "withdraw" in warning_text),
            ("blackBoxWarning", "black box" in warning_text or "blackbox" in warning_text),
        ):
            if found or complete:
                drug.setdefault(field, found)

    return drug


def count_clinical_reports(row: Any) -> Any:
    """Replace a row's `clinicalReports` list with `clinicalReportCount`.

    A missing or null list leaves no count: missing data is not zero reports.
    """
    if isinstance(row, dict):
        reports = row.pop("clinicalReports", None)
        if isinstance(reports, list):
            row["clinicalReportCount"] = len(reports)
    return row


def normalize_clinical_candidate(row: Any) -> Any:
    """Add legacy known-drug row fields to current clinical candidate rows."""
    if not isinstance(row, dict):
        return row

    row.setdefault("phase", clinical_stage_to_phase(row.get("maxClinicalStage")))
    reports = row.get("clinicalReports") or []
    if isinstance(reports, list) and reports:
        first_report = next((item for item in reports if isinstance(item, dict)), {})
        row.setdefault("status", first_report.get("trialOverallStatus"))
    count_clinical_reports(row)

    add_legacy_drug_fields(row.get("drug"))

    diseases = row.get("diseases")
    if isinstance(diseases, list) and diseases:
        disease = next(
            (
                item.get("disease")
                for item in diseases
                if isinstance(item, dict) and isinstance(item.get("disease"), dict)
            ),
            None,
        )
        if disease is not None:
            row.setdefault("disease", disease)

    return row


def validate_required_int(
    value: Any,
    field_name: str,
    *,
    minimum: int = 1,
    maximum: Optional[int] = None,
) -> int:
    """Validate that value is an int within the requested inclusive range."""
    if value is None:
        raise ValidationError(f"{field_name} is required and cannot be None.")
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValidationError(
            f"{field_name} must be an integer >= {minimum}."
        )
    if maximum is not None and value > maximum:
        raise ValidationError(f"{field_name} must be <= {maximum}.")
    return value
