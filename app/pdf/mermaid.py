import asyncio
import base64
import json
import os
import tempfile
import httpx
from typing import Optional
from app.config import settings
from app.core.logging import logger


async def render_mermaid_to_png(mermaid_code: str) -> Optional[bytes]:
    """
    Render Mermaid.js syntax to PNG image bytes using a multi-tiered fallback cascade:
    1. Local @mermaid-js/mermaid-cli (mmdc)
    2. Mermaid.ink rendering service via HTTP
    3. Headless Playwright Chromium
    """
    if not mermaid_code or not mermaid_code.strip():
        return None

    code_clean = mermaid_code.strip()

    # 1. Primary Strategy: Fast Local Mermaid CLI (npx mmdc with puppeteer no-sandbox)
    input_path = None
    output_path = None
    puppeteer_cfg_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".mmd", mode="w", encoding="utf-8", delete=False) as f_in:
            f_in.write(code_clean)
            input_path = f_in.name

        output_path = input_path + ".png"

        # Puppeteer config to allow running without sandbox in containerized/linux environments
        with tempfile.NamedTemporaryFile(suffix=".json", mode="w", encoding="utf-8", delete=False) as f_cfg:
            json.dump({"args": ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"]}, f_cfg)
            puppeteer_cfg_path = f_cfg.name

        proc = await asyncio.create_subprocess_exec(
            "npx", "-y", "@mermaid-js/mermaid-cli",
            "-i", input_path,
            "-o", output_path,
            "-p", puppeteer_cfg_path,
            "-b", "white",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )

        try:
            await asyncio.wait_for(proc.communicate(), timeout=12.0)
            if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
                with open(output_path, "rb") as f_out:
                    png_bytes = f_out.read()
                logger.info("Successfully rendered Mermaid diagram to PNG using local mmdc CLI.")
                return png_bytes
        except asyncio.TimeoutError:
            proc.kill()
            logger.warning("Local mmdc CLI rendering timed out after 12s.")
    except Exception as e:
        logger.warning(f"Mermaid CLI PNG rendering failed: {e}.")
    finally:
        for p in [input_path, output_path, puppeteer_cfg_path]:
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass

    # 2. Secondary Strategy: Mermaid.ink Cloud API Rendering
    try:
        encoded = base64.urlsafe_b64encode(code_clean.encode("utf-8")).decode("ascii")
        ink_url = f"https://mermaid.ink/img/{encoded}"
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.get(ink_url)
            if resp.status_code == 200 and len(resp.content) > 100:
                logger.info("Successfully rendered Mermaid diagram to PNG via Mermaid.ink API.")
                return resp.content
    except Exception as e:
        logger.debug(f"Mermaid.ink rendering attempt failed: {e}.")

    # 3. Tertiary Strategy: Playwright Headless Chromium (only if browser installed)
    if settings.pdf_use_playwright:
        try:
            from playwright.async_api import async_playwright
            async with async_playwright() as p:
                executable = p.chromium.executable_path
                if not os.path.exists(executable):
                    logger.debug("Playwright chromium executable not installed. Skipping Playwright fallback.")
                    return None

                browser = await p.chromium.launch(headless=True)
                page = await browser.new_page()

                html_content = f"""
                <!DOCTYPE html>
                <html>
                <head>
                  <script src="https://cdn.jsdelivr.net/npm/mermaid/dist/mermaid.min.js"></script>
                  <script>mermaid.initialize({{startOnLoad: true, theme: 'default'}});</script>
                </head>
                <body style="background-color: white; margin: 0; padding: 10px;">
                  <div class="mermaid">
                  {code_clean}
                  </div>
                </body>
                </html>
                """

                await page.set_content(html_content)
                await page.wait_for_selector(".mermaid svg", timeout=settings.pdf_mermaid_timeout_ms)
                element = await page.query_selector(".mermaid")
                if element:
                    png_bytes = await element.screenshot(type="png")
                    await browser.close()
                    return png_bytes
                await browser.close()
        except Exception as e:
            logger.debug(f"Playwright rendering attempt failed: {e}.")

    return None


