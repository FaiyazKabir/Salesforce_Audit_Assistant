import base64
import os
import re
from datetime import datetime
from typing import Optional, Dict, Any, List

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


class SegmentPDFGenerator:
    """
    Pipeline for generating styled PDF Data Cloud Segment Audit documentation
    including Master End-to-End Data Flow and sub-reports (CI, DMO, IR).
    """

    def __init__(self):
        self.template_dir = os.path.join(os.path.dirname(__file__), "templates")
        self.css_path = os.path.join(self.template_dir, "styles.css")

    def _md_to_html(self, md_text: str) -> str:
        """Convert Markdown text to HTML safely."""
        if not md_text or not md_text.strip():
            return ""

        # Remove frontmatter if present
        cleaned_md = re.sub(r"^---\s*\n.*?\n---\s*\n", "", md_text.strip(), flags=re.DOTALL)

        # Remove sub-report mermaid blocks since we render them separately
        cleaned_md = re.sub(r"## Sub-Report Diagram \(Mermaid\)\s*\n```mermaid\s*\n.*?\n```\s*\n---", "", cleaned_md, flags=re.DOTALL)
        cleaned_md = re.sub(r"```mermaid\s*\n.*?\n```", "", cleaned_md, flags=re.DOTALL)

        if markdown:
            return markdown.markdown(
                cleaned_md.strip(),
                extensions=["tables", "fenced_code", "toc"]
            )
        else:
            html = cleaned_md.replace("\n\n", "</p><p>").replace("\n", "<br/>")
            return f"<p>{html}</p>"

    def _extract_mermaid(self, raw_content: Optional[str]) -> Optional[str]:
        """Extract raw Mermaid diagram string from markdown content if present."""
        if not raw_content:
            return None
        match = re.search(r"```mermaid\s*\n(.*?)\n```", raw_content, re.DOTALL)
        return match.group(1).strip() if match else None

    async def generate_segment_pdf(
        self,
        segment_api_name: str,
        segment_label: str,
        target_dmo: str,
        org_url: str,
        summary_markdown: str,
        mermaid_code: str,
        key_insights: List[str],
        ci_content: Optional[str] = None,
        dmo_content: Optional[str] = None,
        ir_content: Optional[str] = None
    ) -> bytes:
        """
        Synthesizes Master Segment Audit & Sub-Reports into a single, print-ready PDF binary.
        """
        # 1. Render Master Mermaid diagram to PNG
        master_png = await render_mermaid_to_png(mermaid_code)
        master_b64 = base64.b64encode(master_png).decode("utf-8") if master_png else None

        # 2. Render Sub-report Mermaid diagrams to PNG
        ci_mermaid = self._extract_mermaid(ci_content)
        dmo_mermaid = self._extract_mermaid(dmo_content)
        ir_mermaid = self._extract_mermaid(ir_content)

        ci_png = await render_mermaid_to_png(ci_mermaid) if ci_mermaid else None
        dmo_png = await render_mermaid_to_png(dmo_mermaid) if dmo_mermaid else None
        ir_png = await render_mermaid_to_png(ir_mermaid) if ir_mermaid else None

        ci_b64 = base64.b64encode(ci_png).decode("utf-8") if ci_png else None
        dmo_b64 = base64.b64encode(dmo_png).decode("utf-8") if dmo_png else None
        ir_b64 = base64.b64encode(ir_png).decode("utf-8") if ir_png else None

        # 3. Convert Markdown narratives to HTML
        master_html = self._md_to_html(summary_markdown)
        ci_html = self._md_to_html(ci_content) if ci_content else ""
        dmo_html = self._md_to_html(dmo_content) if dmo_content else ""
        ir_html = self._md_to_html(ir_content) if ir_content else ""

        # 4. Load CSS
        css_content = ""
        if os.path.exists(self.css_path):
            with open(self.css_path, "r", encoding="utf-8") as f:
                css_content = f.read()

        now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M")

        # 5. Build Key Insights HTML
        insights_html = ""
        if key_insights:
            items = "".join([f"<li>{item}</li>" for item in key_insights])
            insights_html = f"""
            <div class="audit-section key-steps-section">
                <h2 class="section-heading">Key Audit Findings & Data Insights</h2>
                <div class="steps-box">
                    <ul class="audit-steps-list">
                        {items}
                    </ul>
                </div>
            </div>
            """

        # 6. Build Master Diagram HTML
        master_diagram_html = ""
        if master_b64:
            master_diagram_html = f"""
            <div class="audit-section diagram-section">
                <h2 class="section-heading">End-to-End Segment Data Flow Architecture</h2>
                <div class="diagram-card">
                    <div class="diagram-header">Master Data Flow Pipeline (Rendered Model)</div>
                    <div class="diagram-body">
                        <img src="data:image/png;base64,{master_b64}" alt="Segment End-to-End Data Flow">
                    </div>
                    <div class="diagram-footer">Figure 1.0: End-to-End Data Transformation, Identity Resolution, Insights, and Segment Audience Filtering</div>
                </div>
            </div>
            """
        elif mermaid_code:
            master_diagram_html = f"""
            <div class="audit-section diagram-section">
                <h2 class="section-heading">End-to-End Segment Data Flow Specification</h2>
                <div class="diagram-card">
                    <div class="diagram-header">Master Diagram Source (Mermaid Specification)</div>
                    <div class="diagram-body">
                        <pre class="mermaid-code"><code>{mermaid_code}</code></pre>
                    </div>
                </div>
            </div>
            """

        # 7. Helper for Sub-Report Section HTML
        def build_sub_section_html(title: str, sub_html: str, b64_img: Optional[str], raw_m: Optional[str], fig_num: str) -> str:
            if not sub_html and not b64_img and not raw_m:
                return ""

            diag_html = ""
            if b64_img:
                diag_html = f"""
                <div class="diagram-card">
                    <div class="diagram-header">{title} Sub-System Flowchart</div>
                    <div class="diagram-body">
                        <img src="data:image/png;base64,{b64_img}" alt="{title} Diagram">
                    </div>
                    <div class="diagram-footer">Figure {fig_num}: Sub-Report System Architecture & Entity Relationships</div>
                </div>
                """
            elif raw_m:
                diag_html = f"""
                <div class="diagram-card">
                    <div class="diagram-header">{title} Diagram Specification</div>
                    <div class="diagram-body">
                        <pre class="mermaid-code"><code>{raw_m}</code></pre>
                    </div>
                </div>
                """

            return f"""
            <div class="audit-section summary-section" style="page-break-before: always;">
                <h2 class="section-heading">Sub-Report Audit: {title}</h2>
                {diag_html}
                <div style="margin-top: 15px;">
                    {sub_html}
                </div>
            </div>
            """

        ci_section_html = build_sub_section_html("Calculated Insights (CI)", ci_html, ci_b64, ci_mermaid, "2.1")
        dmo_section_html = build_sub_section_html("Data Model Objects (DMO / DLO)", dmo_html, dmo_b64, dmo_mermaid, "2.2")
        ir_section_html = build_sub_section_html("Identity Resolution (IR)", ir_html, ir_b64, ir_mermaid, "2.3")

        # 8. Assemble Full HTML Document
        full_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Salesforce Data Cloud Segment Audit - {segment_label}</title>
    <style>
        {css_content}
    </style>
</head>
<body>

    <!-- Document Header -->
    <div class="audit-header">
        <div class="header-top">
            <div class="company-logo">
                <span class="logo-accent">SALESFORCE DATA CLOUD</span> AUDIT ASSISTANCE
            </div>
            <div class="audit-badge">
                MASTER AUDIT REPORT
            </div>
        </div>
        <h1 class="document-title">{segment_label or segment_api_name}</h1>
        <p class="document-subtitle">Enterprise Data Cloud Segment Pipeline & Entity Lineage Audit</p>
    </div>

    <!-- Metadata Grid -->
    <div class="meta-grid">
        <div class="meta-item">
            <span class="meta-label">Segment API Name:</span>
            <span class="meta-value"><code>{segment_api_name}</code></span>
        </div>
        <div class="meta-item">
            <span class="meta-label">Target DMO:</span>
            <span class="meta-value"><code>{target_dmo}</code></span>
        </div>
        <div class="meta-item">
            <span class="meta-label">Audit Timestamp:</span>
            <span class="meta-value">{now_str} UTC</span>
        </div>
        <div class="meta-item">
            <span class="meta-label">Audit Status:</span>
            <span class="meta-value badge-success">AUDITED & VALIDATED</span>
        </div>
    </div>

    <!-- Master Findings -->
    {insights_html}

    <!-- Master Diagram -->
    {master_diagram_html}

    <!-- Master Summary Narrative -->
    <div class="audit-section summary-section">
        <h2 class="section-heading">Master Segment Audit Narrative</h2>
        {master_html}
    </div>

    <!-- Sub-Reports -->
    {ci_section_html}
    {dmo_section_html}
    {ir_section_html}

    <!-- Footer Notice -->
    <div class="audit-footer-notice">
        <strong>Confidentiality Notice:</strong> This document was automatically generated by Salesforce Audit Assistance Engine for Data Cloud Segments. It contains proprietary data architecture analysis, calculated insight metrics, identity resolution rulesets, and compliance assessments intended for authorized auditors and system administrators.
    </div>

</body>
</html>
"""

        # 9. Convert HTML to PDF using WeasyPrint
        if HTML:
            try:
                pdf_bytes = HTML(string=full_html).write_pdf()
                logger.info(f"Successfully generated PDF for segment '{segment_api_name}' ({len(pdf_bytes)} bytes).")
                return pdf_bytes
            except Exception as e:
                logger.warning(f"WeasyPrint rendering failed for segment '{segment_api_name}': {e}. Returning HTML document.")

        return full_html.encode("utf-8")


segment_pdf_generator = SegmentPDFGenerator()
