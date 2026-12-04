"""Public API surfaces for Open Targets MCP tool classes.

FastMCP registers and dispatches the tools in `opentargets_mcp.server`.
"""

from .disease import DiseaseApi
from .drug import DrugApi
from .evidence import EvidenceApi
from .graphql import GraphqlApi
from .meta import MetaApi
from .search import SearchApi
from .study import StudyApi
from .target import TargetApi
from .variant import VariantApi
from .workflows import WorkflowApi

__all__ = [
    "DiseaseApi",
    "DrugApi",
    "EvidenceApi",
    "GraphqlApi",
    "MetaApi",
    "SearchApi",
    "StudyApi",
    "TargetApi",
    "VariantApi",
    "WorkflowApi",
]
