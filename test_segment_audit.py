import asyncio
from pathlib import Path
from app.ai.segment_analyzer import segment_analyzer
from app.storage.segment_md_storage import segment_md_storage
from app.salesforce.client import sf_client


async def test_segment_audit_pipeline():
    segment_api_name = "High_Value_Loyalty_Customers"
    org_url = "https://test.my.salesforce.com"

    print(f"Testing Segment Audit pipeline for '{segment_api_name}'...")

    # 1. Execute full segment audit pipeline
    result = await segment_analyzer.analyze_segment(segment_api_name, org_url=org_url)

    assert result["segment_api_name"] == segment_api_name, f"Expected {segment_api_name}, got {result['segment_api_name']}"
    assert result["target_dmo"] == "UnifiedIndividual__dlm", f"Expected UnifiedIndividual__dlm, got {result['target_dmo']}"
    assert len(result["key_insights"]) > 0, "Expected non-empty key insights"
    assert "mermaid" in result["mermaid_code"].lower() or "flowchart" in result["mermaid_code"].lower(), "Expected mermaid diagram code"

    # 2. Check storage file outputs
    storage_dir = Path("storage/segments") / segment_api_name
    assert (storage_dir / "ci.md").exists(), "ci.md file does not exist"
    assert (storage_dir / "dmo.md").exists(), "dmo.md file does not exist"
    assert (storage_dir / "ir.md").exists(), "ir.md file does not exist"
    assert (storage_dir / "segment_audit.md").exists(), "segment_audit.md file does not exist"

    # 3. Load bundle from storage
    bundle = segment_md_storage.load_segment_bundle(segment_api_name)
    assert bundle is not None, "Failed to load segment bundle"
    assert bundle["segment_api_name"] == segment_api_name
    assert bundle["ci_content"] is not None
    assert bundle["dmo_content"] is not None
    assert bundle["ir_content"] is not None

    print("\nSUCCESS: Segment Audit Pipeline Test PASSED completely!")
    print(f"Master file saved at: {result['storage_path']}")
    print(f"CI Sub-Report saved at: {result['ci_file_path']}")
    print(f"DMO Sub-Report saved at: {result['dmo_file_path']}")
    print(f"IR Sub-Report saved at: {result['ir_file_path']}")


if __name__ == "__main__":
    asyncio.run(test_segment_audit_pipeline())
