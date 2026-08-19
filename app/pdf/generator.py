import base64
import os
import re
from datetime import datetime
from typing import Optional, Dict, Any
try:
    import markdown  # type: ignore
except ImportError:
    markdown = None

try:
    from weasyprint import HTML  # type: ignore
except (ImportError, Exception):
    HTML = None


from app.core.logging import logger

from app.pdf.mermaid import render_mermaid_to_png


class PDFGenerator:
    """
    Pipeline for generating styled PDF documentation from LLM markdown analysis.
    """

    def __init__(self):
        self.template_dir = os.path.join(os.path.dirname(__file__), "templates")
        self.css_path = os.path.join(self.template_dir, "styles.css")
        self.html_template_path = os.path.join(self.template_dir, "document.html")

    async def generate_pdf(
        self,
        flow_api_name: str,
        flow_label: str,
        process_type: str,
        summary_markdown: str,
        mermaid_diagram: str,
        key_steps: list[str]
    ) -> bytes:
        # 1. Render Mermaid diagram to PNG (or fallback)
        png_bytes = await render_mermaid_to_png(mermaid_diagram)
        b64_image: Optional[str] = None
        if png_bytes:
            b64_image = base64.b64encode(png_bytes).decode("utf-8")

        # 2. Convert Markdown summary to HTML
        if markdown:
            html_summary = markdown.markdown(
                summary_markdown,
                extensions=["tables", "fenced_code", "toc"]
            )
        else:
            # Basic fallback markdown formatting
            html_summary = summary_markdown.replace("\n\n", "</p><p>").replace("\n", "<br/>")
            html_summary = f"<p>{html_summary}</p>"


        # 3. Load CSS & HTML Template
        with open(self.css_path, "r", encoding="utf-8") as f:
            css_content = f.read()

        with open(self.html_template_path, "r", encoding="utf-8") as f:
            html_template = f.read()

        # 4. Fill HTML template
        now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M")
        
        full_html = html_template
        full_html = full_html.replace("{{ flow_label }}", flow_label or flow_api_name)
        full_html = full_html.replace("{{ flow_api_name }}", flow_api_name)
        full_html = full_html.replace("{{ process_type }}", process_type or "Flow")
        full_html = full_html.replace("{{ generated_at }}", now_str)
        full_html = full_html.replace("{{ css_content }}", css_content)
        full_html = full_html.replace("{{ summary_html | safe }}", html_summary)

        # Handle key_steps block
        if key_steps:
            steps_html = "".join([f"<li>{step}</li>" for step in key_steps])
            full_html = re.sub(
                r"\{%\s*if key_steps\s*%\}(.*?)\{%\s*for step in key_steps\s*%\}.*?\{%\s*endfor\s*%\}(.*?)\{%\s*endif\s*%\}",
                r"\1" + steps_html + r"\2",
                full_html,
                flags=re.DOTALL
            )
        else:
            full_html = re.sub(
                r"\{%\s*if key_steps\s*%\}.*?\{%\s*endif\s*%\}",
                "",
                full_html,
                flags=re.DOTALL
            )

        # Handle diagram block
        if b64_image:
            # Keep image block, remove raw block
            full_html = full_html.replace("{{ mermaid_image_b64 }}", b64_image)
            full_html = re.sub(
                r"\{%\s*if mermaid_image_b64\s*%\}(.*?)\{%\s*elif mermaid_raw\s*%\}.*?\{%\s*endif\s*%\}",
                r"\1",
                full_html,
                flags=re.DOTALL
            )
        elif mermaid_diagram:
            full_html = full_html.replace("{{ mermaid_raw }}", mermaid_diagram)
            full_html = re.sub(
                r"\{%\s*if mermaid_image_b64\s*%\}.*?\{%\s*elif mermaid_raw\s*%\}(.*?)\{%\s*endif\s*%\}",
                r"\1",
                full_html,
                flags=re.DOTALL
            )
        else:
            full_html = re.sub(
                r"\{%\s*if mermaid_image_b64\s*%\}.*?\{%\s*endif\s*%\}",
                "",
                full_html,
                flags=re.DOTALL
            )

        # 5. Convert HTML to PDF using WeasyPrint (with fallback if WeasyPrint system libraries not available)
        if HTML:
            try:
                pdf_bytes = HTML(string=full_html).write_pdf()
                return pdf_bytes
            except Exception as e:
                logger.warning(f"WeasyPrint rendering failed: {e}. Falling back to HTML document output.")
        
        return full_html.encode("utf-8")




pdf_generator = PDFGenerator()
