import os
import json
import re
from typing import Optional, Dict, Any, List
from pathlib import Path
from app.core.logging import logger

BASE_SEGMENT_STORAGE_DIR = Path("storage/segments")


def ensure_segment_dir(segment_api_name: str) -> Path:
    """Ensure the segment storage sub-directory exists."""
    target_dir = BASE_SEGMENT_STORAGE_DIR / segment_api_name
    target_dir.mkdir(parents=True, exist_ok=True)
    return target_dir


class SegmentMarkdownStorage:
    """
    Local filesystem storage manager for Data Cloud Segment Audit Markdown (.md) documents,
    storing both sub-reports (Calculated Insights, DMO/DLO, Identity Resolution) and Master Segment Audit files.
    """

    @staticmethod
    def save_sub_report(
        segment_api_name: str,
        report_type: str,  # 'ci', 'dmo', or 'ir'
        summary_markdown: str,
        mermaid_code: Optional[str] = None
    ) -> str:
        """
        Store an individual sub-report (.md) file (ci.md, dmo.md, or ir.md).
        Returns the absolute storage file path.
        """
        target_dir = ensure_segment_dir(segment_api_name)
        file_path = target_dir / f"{report_type}.md"

        mermaid_section = ""
        if mermaid_code and mermaid_code.strip():
            mermaid_section = f"\n\n## Sub-Report Diagram (Mermaid)\n\n```mermaid\n{mermaid_code.strip()}\n```\n\n---"

        content = f"""---
segment_api_name: "{segment_api_name}"
report_type: "{report_type}"
---

# Data Cloud Sub-Report: {report_type.upper()} Audit for Segment `{segment_api_name}`
{mermaid_section}

{summary_markdown.strip()}
"""
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(content)

        # Upload to Cloudflare R2 Bucket
        from app.storage.r2_storage import r2_storage
        r2_key = f"segments/{segment_api_name}/{report_type}.md"
        r2_storage.upload_file(str(file_path), r2_key)

        logger.info(f"Saved {report_type.upper()} sub-report to local: {file_path} and R2 key: '{r2_key}'")
        return str(file_path.resolve())


    @staticmethod
    def save_master_report(
        segment_api_name: str,
        segment_label: str,
        target_dmo: str,
        org_url: str,
        summary_markdown: str,
        mermaid_code: str,
        key_insights: List[str],
        sample_rows: List[Dict[str, Any]]
    ) -> str:
        """
        Store the comprehensive Master Segment Audit documentation to segment_audit.md.
        Returns the absolute file path.
        """
        target_dir = ensure_segment_dir(segment_api_name)
        file_path = target_dir / "segment_audit.md"

        # Format sample data markdown table
        sample_table = ""
        if sample_rows:
            headers = list(sample_rows[0].keys())
            header_row = "| " + " | ".join(headers) + " |"
            divider_row = "| " + " | ".join(["---"] * len(headers)) + " |"
            data_rows = []
            for row in sample_rows[:10]:
                data_rows.append("| " + " | ".join([str(row.get(h, "")) for h in headers]) + " |")
            sample_table = f"## Sample Preview Data (First {len(sample_rows)} Rows)\n\n" + "\n".join([header_row, divider_row] + data_rows) + "\n\n---"

        content = f"""---
segment_api_name: "{segment_api_name}"
segment_label: "{segment_label}"
target_dmo: "{target_dmo}"
org_url: "{org_url}"
key_insights: {json.dumps(key_insights)}
---

# Salesforce Data Cloud Segment Audit: {segment_label} (`{segment_api_name}`)

**Org Instance URL**: `{org_url}`  
**Target DMO**: `{target_dmo}`

---

## End-to-End Segment Data Flow (Mermaid)

```mermaid
{mermaid_code.strip()}
```

---

{sample_table}

{summary_markdown.strip()}
"""
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(content)

        # Upload Master Segment Audit Report to Cloudflare R2 Bucket
        from app.storage.r2_storage import r2_storage
        r2_key = f"segments/{segment_api_name}/segment_audit.md"
        r2_storage.upload_file(str(file_path), r2_key)

        logger.info(f"Saved master segment audit markdown to local: {file_path} and R2 key: '{r2_key}'")
        return str(file_path.resolve())


    @staticmethod
    def load_segment_bundle(segment_api_name: str) -> Optional[Dict[str, Any]]:
        """
        Load cached segment documentation bundle from local storage.
        """
        target_dir = BASE_SEGMENT_STORAGE_DIR / segment_api_name
        master_file = target_dir / "segment_audit.md"

        if not master_file.exists():
            # Try restoring from Cloudflare R2 Bucket if local file is missing
            from app.storage.r2_storage import r2_storage
            r2_key = f"segments/{segment_api_name}/segment_audit.md"
            r2_content = r2_storage.download_content(r2_key)
            if r2_content:
                ensure_segment_dir(segment_api_name)
                with open(master_file, "w", encoding="utf-8") as f:
                    f.write(r2_content)
                for sub in ["ci", "dmo", "ir"]:
                    sub_content = r2_storage.download_content(f"segments/{segment_api_name}/{sub}.md")
                    if sub_content:
                        with open(target_dir / f"{sub}.md", "w", encoding="utf-8") as sf:
                            sf.write(sub_content)
                logger.info(f"Restored segment audit documentation for '{segment_api_name}' from Cloudflare R2 bucket.")
            else:
                return None


        try:
            with open(master_file, "r", encoding="utf-8") as f:
                content = f.read()

            key_insights = []
            org_url = ""
            segment_label = segment_api_name
            target_dmo = ""

            frontmatter_match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", content, re.DOTALL)
            if frontmatter_match:
                header_raw, body_raw = frontmatter_match.groups()
                for line in header_raw.splitlines():
                    if line.startswith("org_url:"):
                        org_url = line.split(":", 1)[1].strip().strip('"')
                    elif line.startswith("segment_label:"):
                        segment_label = line.split(":", 1)[1].strip().strip('"')
                    elif line.startswith("target_dmo:"):
                        target_dmo = line.split(":", 1)[1].strip().strip('"')
                    elif line.startswith("key_insights:"):
                        try:
                            key_insights = json.loads(line.split(":", 1)[1].strip())
                        except Exception:
                            pass
                body = body_raw
            else:
                body = content

            mermaid_match = re.search(r"```mermaid\s*\n(.*?)\n```", body, re.DOTALL)
            mermaid_code = mermaid_match.group(1).strip() if mermaid_match else ""

            summary_markdown = re.sub(r"## End-to-End Segment Data Flow \(Mermaid\)\s*\n```mermaid\s*\n.*?\n```\s*\n---", "", body, flags=re.DOTALL).strip()
            summary_markdown = re.sub(r"^# Salesforce Data Cloud Segment Audit:.*?\n\n\*\*Org Instance URL\*\*:.*?\n\n---", "", summary_markdown, flags=re.DOTALL).strip()

            ci_file = target_dir / "ci.md"
            dmo_file = target_dir / "dmo.md"
            ir_file = target_dir / "ir.md"

            def read_sub(fpath: Path) -> Optional[str]:
                if fpath.exists():
                    with open(fpath, "r", encoding="utf-8") as sf:
                        return sf.read()
                return None

            return {
                "segment_api_name": segment_api_name,
                "segment_label": segment_label,
                "target_dmo": target_dmo,
                "org_url": org_url,
                "summary_markdown": summary_markdown,
                "mermaid_diagram": mermaid_code,
                "mermaid_code": mermaid_code,
                "key_insights": key_insights,
                "storage_path": str(master_file.resolve()),
                "ci_content": read_sub(ci_file),
                "dmo_content": read_sub(dmo_file),
                "ir_content": read_sub(ir_file)
            }
        except Exception as e:
            logger.error(f"Error reading local segment storage for '{segment_api_name}': {e}")
            return None


segment_md_storage = SegmentMarkdownStorage()
