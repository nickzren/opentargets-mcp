# tests/conftest.py
import pathlib

import pytest
from opentargets_mcp.queries import OpenTargetsClient

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]

# Common test identifiers that can be used across different test files
TEST_TARGET_ID_BRAF = "ENSG00000157764"  # BRAF
TEST_TARGET_ID_EGFR = "ENSG00000146648"  # EGFR
TEST_DISEASE_ID_ASTHMA = "MONDO_0004979"  # Asthma
TEST_DISEASE_ID_MELANOMA = "MONDO_0005105"  # Melanoma
TEST_DRUG_ID_VEMURAFENIB = "CHEMBL1229517"  # Vemurafenib
TEST_DRUG_ID_OSIMERTINIB = "CHEMBL3353410"  # Osimertinib
TEST_VARIANT_ID_1 = "1_154453788_C_T"
TEST_STUDY_ID = "GCST90002357"  # Example GWAS study


def pytest_collection_modifyitems(items):
    """Mark every test that calls the Open Targets API, so `-m "not live"` runs offline."""
    for item in items:
        if "client" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.live)


@pytest.fixture(scope="function")
async def client():
    """
    Provides an OpenTargetsClient instance for each test function.
    Ensures the client session is created in the correct event loop and closed afterwards.
    """
    ot_client = OpenTargetsClient()
    # Ensure the client has an active session before yielding
    # This can be important if _ensure_session is not called by the first operation in a test
    await ot_client._ensure_session()
    yield ot_client
    # Ensure client session is closed after each test
    await ot_client.close()
