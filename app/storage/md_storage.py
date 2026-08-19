import os
import json
import re
from typing import Optional, Dict, Any, List
from pathlib import Path
from app.core.logging import logger

STORAGE_DIR = Path("storage/flows")


def ensure_storage_dir() -> Path:
    """Ensure the local markdown storage directory exists."""
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    return STORAGE_DIR


class FlowMarkdownStorage:
    """
    Local filesystem storage manager for analyzed Salesforce Flow Markdown (.md) documents.
    """

    @staticmethod
    def save_flow_markdown(
        flow_api_name: str,
        flow_label: str,
        org_url: str,
        summary_markdown: str,
        mermaid_code: str,
        key_steps: List[str]
    ) -> str:
        """
        Store flow audit documentation and Mermaid diagram code to a local .md file.
        Returns the absolute storage file path.
        """
        target_dir = ensure_storage_dir()
        file_path = target_dir / f"{flow_api_name}.md"

        # Format clean Markdown file content
        content = f"""---
flow_api_name: "{flow_api_name}"
flow_label: "{flow_label}"
org_url: "{org_url}"
key_steps: {json.dumps(key_steps)}
---

# Salesforce Flow Audit Documentation: {flow_label} ({flow_api_name})

**Org Instance URL**: `{org_url}`

---

## Process Flowchart (Mermaid)

```mermaid
{mermaid_code.strip()}
```

---

{summary_markdown.strip()}
"""

        with open(file_path, "w", encoding="utf-8") as f:
            f.write(content)

        # Upload Flow Audit Report to Cloudflare R2 Bucket
        from app.storage.r2_storage import r2_storage
        r2_key = f"flows/{flow_api_name}.md"
        r2_storage.upload_file(str(file_path), r2_key)

        logger.info(f"Saved flow markdown documentation to local storage: {file_path} and R2 key: '{r2_key}'")
        return str(file_path.resolve())

    @staticmethod
    def load_flow_markdown(flow_api_name: str) -> Optional[Dict[str, Any]]:
        """
        Load cached flow documentation from local .md file or Cloudflare R2 bucket.
        """
        target_dir = ensure_storage_dir()
        file_path = target_dir / f"{flow_api_name}.md"

        if not file_path.exists():
            # Try restoring from Cloudflare R2 Bucket
            from app.storage.r2_storage import r2_storage
            r2_key = f"flows/{flow_api_name}.md"
            r2_content = r2_storage.download_content(r2_key)
            if r2_content:
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(r2_content)
                logger.info(f"Restored flow markdown documentation for '{flow_api_name}' from Cloudflare R2 bucket.")
            else:
                return None


        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()

            # Parse frontmatter header if present
            key_steps = []
            org_url = ""
            flow_label = flow_api_name

            frontmatter_match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", content, re.DOTALL)
            if frontmatter_match:
                header_raw, body_raw = frontmatter_match.groups()
                for line in header_raw.splitlines():
                    if line.startswith("org_url:"):
                        org_url = line.split(":", 1)[1].strip().strip('"')
                    elif line.startswith("flow_label:"):
                        flow_label = line.split(":", 1)[1].strip().strip('"')
                    elif line.startswith("key_steps:"):
                        try:
                            key_steps = json.loads(line.split(":", 1)[1].strip())
                        except Exception:
                            pass
                body = body_raw
            else:
                body = content

            # Extract Mermaid block
            mermaid_match = re.search(r"```mermaid\s*\n(.*?)\n```", body, re.DOTALL)
            mermaid_code = mermaid_match.group(1).strip() if mermaid_match else ""

            # Remove Mermaid section from summary to get pure summary_markdown
            summary_markdown = re.sub(r"## Process Flowchart \(Mermaid\)\s*\n```mermaid\s*\n.*?\n```\s*\n---", "", body, flags=re.DOTALL).strip()
            summary_markdown = re.sub(r"^# Salesforce Flow Audit Documentation:.*?\n\n\*\*Org Instance URL\*\*:.*?\n\n---", "", summary_markdown, flags=re.DOTALL).strip()

            return {
                "flow_api_name": flow_api_name,
                "flow_label": flow_label,
                "org_url": org_url,
                "summary_markdown": summary_markdown,
                "mermaid_diagram": mermaid_code,
                "mermaid_code": mermaid_code,
                "key_steps": key_steps,
                "storage_path": str(file_path.resolve())
            }
        except Exception as e:
            logger.error(f"Error reading local markdown storage for '{flow_api_name}': {e}")
            return None


md_storage = FlowMarkdownStorage()
