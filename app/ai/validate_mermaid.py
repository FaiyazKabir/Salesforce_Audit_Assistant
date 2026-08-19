import asyncio
import tempfile
import os
import re
from typing import Tuple, Optional
from app.core.logging import logger



def sanitize_mermaid_code(code: str) -> str:
    """Sanitizes raw Mermaid DSL code from LLM output to fix common syntax issues."""
    if not code:
        return ""
    code = code.strip()
    # Strip markdown code fences
    code = re.sub(r"^```(?:mermaid)?\s*", "", code, flags=re.IGNORECASE)
    code = re.sub(r"\s*```$", "", code).strip()

    lines = code.splitlines()
    clean_lines = []
    for line in lines:
        l = line.rstrip()
        if not l:
            continue
        # Convert unquoted node text with special characters inside brackets A[Some (Text)] to A["Some (Text)"]
        l = re.sub(r'(\b[A-Za-z0-9_]+\s*)\[([^"\]\n]+)\]', r'\1["\2"]', l)
        clean_lines.append(l)

    return "\n".join(clean_lines)


async def validate_mermaid_with_cli(mermaid_code: str) -> Tuple[bool, Optional[str]]:
    """
    Validates Mermaid diagram code using the official @mermaid-js/mermaid-cli (mmdc).
    Returns (is_valid, error_message).
    """
    if not mermaid_code or not isinstance(mermaid_code, str):
        return False, "Mermaid diagram code is empty."

    code = sanitize_mermaid_code(mermaid_code)
    if not (code.startswith("flowchart") or code.startswith("graph") or code.startswith("sequenceDiagram") or code.startswith("erDiagram") or code.startswith("classDiagram")):
        return False, "Mermaid code must start with 'flowchart', 'graph', 'sequenceDiagram', 'erDiagram', or 'classDiagram'."


    import shutil
    import glob
    import json

    mmdc_path = shutil.which("mmdc")
    npx_path = shutil.which("npx")

    if not mmdc_path and not npx_path:
        logger.warning("Neither 'mmdc' nor 'npx' found in PATH. Using internal syntax validation fallback.")
        if "-->" not in code and "->" not in code and "--" not in code:
            return False, "Mermaid diagram missing connection syntax."
        return True, None

    # Locate Chromium executable from system PATH or Playwright cache
    chrome_executable = None
    for bin_name in ["chromium", "chromium-browser", "google-chrome", "chrome"]:
        p = shutil.which(bin_name)
        if p:
            chrome_executable = p
            break
    if not chrome_executable:
        pw_matches = glob.glob("/root/.cache/ms-playwright/chromium-*/chrome-linux/chrome") or glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux/chrome"))
        if pw_matches:
            chrome_executable = pw_matches[0]

    # Write mermaid code to temporary file
    with tempfile.NamedTemporaryFile("w", suffix=".mmd", delete=False, encoding="utf-8") as f:
        f.write(code)
        temp_input = f.name

    temp_output = temp_input + ".svg"
    puppeteer_cfg = temp_input + "_puppeteer.json"

    pup_data = {"args": ["--no-sandbox", "--disable-setuid-sandbox"]}
    if chrome_executable:
        pup_data["executablePath"] = chrome_executable

    with open(puppeteer_cfg, "w", encoding="utf-8") as pf:
        json.dump(pup_data, pf)


    try:
        if mmdc_path:
            cmd = [mmdc_path, "-i", temp_input, "-o", temp_output, "-p", puppeteer_cfg]
        else:
            cmd = [npx_path, "--yes", "@mermaid-js/mermaid-cli", "-i", temp_input, "-o", temp_output, "-p", puppeteer_cfg]

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )

        stdout, stderr = await proc.communicate()

        if proc.returncode == 0:
            return True, None
        else:
            err_msg = stderr.decode("utf-8").strip() or stdout.decode("utf-8").strip() or "Mermaid syntax error"
            lines = [l for l in err_msg.splitlines() if "Error" in l or "Parse" in l or "Syntax" in l]
            clean_err = "\n".join(lines) if lines else err_msg[:300]
            return False, clean_err
    except Exception as e:
        logger.warning(f"Mermaid CLI validation execution error: {e}. Falling back to internal validation.")
        if "-->" not in code and "->" not in code and "--" not in code:
            return False, "Mermaid diagram missing connection arrows (e.g. -->)."
        return True, None
    finally:
        for p in [temp_input, temp_output, puppeteer_cfg]:
            if os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass

