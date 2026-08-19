# Implementation Plan: Salesforce Data Cloud Segment Audit Reports

This document presents the detailed architectural blueprint and implementation plan for adding **Segment Audit Reports** to the Salesforce Audit Assistance platform. 

The system leverages a **4-stage concurrent and agentic pipeline**: executing three sub-report LLM analyses in parallel (`asyncio.gather`), conditionally generating Mermaid diagrams with CLI-based validation exit clauses, and finally aggregating the sub-reports alongside segment query definitions and 10 sample data rows to synthesize a master Segment Audit Report.

---

## 1. System Dataflow & Sequence Architecture

The diagram below illustrates the concurrent dataflow and agentic looping structure:

```mermaid
sequenceDiagram
    autonumber
    actor User as Client / API User
    participant Route as GET/POST /api/v1/segments
    participant Client as SalesforceClient (Data Cloud)
    participant Engine as SegmentAnalyzer Engine
    participant LLM as Primary/Fallback LLM (Gemini/Groq)
    participant CLI as Mermaid CLI Validator
    participant Store as SegmentMDStorage & DB

    User->>Route: POST /api/v1/segments/{segment_api_name}/analyze
    Route->>Store: Check Cache (API name, Org URL, File exists)
    alt Cache HIT
        Store-->>Route: Return cached SegmentAnalysisResponse
        Route-->>User: 200 OK (is_cached=True)
    else Cache MISS
        Route->>Client: Fetch Segment Metadata, CI, DMO, IR & Sample 10 Rows
        Client-->>Route: Return raw Segment context payload

        par 1. Calculated Insights Sub-Report (Parallel)
            Engine->>LLM: 1.1 Analyze CI metadata
            LLM-->>Engine: Returns {summary_markdown, mermaid_diagram_needed: True/False}
            opt if mermaid_diagram_needed == True
                loop Agentic Looping (Max 3 retries)
                    Engine->>LLM: 1.2 Generate CI Mermaid Diagram
                    LLM-->>Engine: Return candidate Mermaid code
                    Engine->>CLI: Validate syntax via mmdc CLI
                    CLI-->>Engine: (Valid / Syntax Error)
                end
            end
            Engine->>Store: Save ci_{segment_api_name}.md

        and 2. DMO / DLO Sub-Report (Parallel)
            Engine->>LLM: 2.1 Analyze DMO & Entity Relationships
            LLM-->>Engine: Returns {summary_markdown, mermaid_diagram_needed: True/False}
            opt if mermaid_diagram_needed == True
                loop Agentic Looping (Max 3 retries)
                    Engine->>LLM: 2.2 Generate DMO Relationship Diagram
                    LLM-->>Engine: Return candidate Mermaid code
                    Engine->>CLI: Validate syntax via mmdc CLI
                    CLI-->>Engine: (Valid / Syntax Error)
                end
            end
            Engine->>Store: Save dmo_{segment_api_name}.md

        and 3. Identity Resolution (IR) Sub-Report (Parallel)
            Engine->>LLM: 3.1 Analyze IR Rulesets & Match/Reconciliation Rules
            LLM-->>Engine: Returns {summary_markdown, mermaid_diagram_needed: True/False}
            opt if mermaid_diagram_needed == True
                loop Agentic Looping (Max 3 retries)
                    Engine->>LLM: 3.2 Generate IR Match Flow Diagram
                    LLM-->>Engine: Return candidate Mermaid code
                    Engine->>CLI: Validate syntax via mmdc CLI
                    CLI-->>Engine: (Valid / Syntax Error)
                end
            end
            Engine->>Store: Save ir_{segment_api_name}.md
        end

        Note over Engine: All 3 parallel sub-reports completed (asyncio.gather)

        rect rgb(235, 245, 255)
            Note over Engine: 4. Master Segment Synthesis
            Engine->>LLM: 4.1 Synthesize Master Report (CI .md + DMO .md + IR .md + Segment Query + 10 Sample Rows)
            LLM-->>Engine: Returns Master Segment Markdown Summary
            loop Agentic Looping (Max 3 retries)
                Engine->>LLM: 4.2 Generate Master Segment Data Flow Mermaid Diagram
                LLM-->>Engine: Return candidate Mermaid code
                Engine->>CLI: Validate syntax via mmdc CLI
                CLI-->>Engine: (Valid / Syntax Error)
            end
        end

        Engine->>Store: Save segment_{segment_api_name}.md & Master Bundle
        Engine->>Store: Upsert Segment DB Registry Record
        Engine-->>Route: Return SegmentAnalysisResponse
        Route-->>User: 200 OK (is_cached=False)
    end
```

---

## 2. Component Design & Implementation Details

### Component A: Database Models & Repositories (`app/db/models.py`, `app/db/repository.py`)
- **`Segment` Model**:
  - `id`: Integer Primary Key
  - `segment_api_name`: String (Indexed, Unique)
  - `segment_label`: String
  - `target_dmo`: String (e.g., `UnifiedIndividual__dlm`)
  - `segment_query`: Text (SQL / Segment criteria JSON)
  - `total_member_count`: Integer
  - `org_url`: String
  - `summary_markdown`: Text (Master report markdown)
  - `mermaid_code`: Text (Master diagram code)
  - `storage_path`: String (Path to master `.md` document)
  - `ci_storage_path`, `dmo_storage_path`, `ir_storage_path`: String
  - `is_analyzed`: Boolean
- **`SegmentDownload` Model**:
  - Download history log tracking `segment_api_name`, `downloaded_at`, `model_used`, `pdf_size_bytes`, `processing_ms`, `downloaded_by_user_id`.
- **`SegmentRepository`**:
  - `bulk_upsert_segments(sf_segments)`
  - `get_segment_by_api_name(api_name, org_url)`
  - `save_analysis(...)`
  - `record_download(...)`

---

### Component B: Salesforce Data Cloud Client (`app/salesforce/client.py`)
Add methods for Data Cloud metadata & preview query fetching:
1. `list_segments(status_filter: str)`: Queries Data Cloud REST / SOQL endpoints (`MarketSegment`, `SegmentDefinition`) with full mock fallback array for offline mode.
2. `get_segment_details(segment_api_name: str)`: Returns segment metadata, SQL query definition, target object, member count, and status.
3. `get_segment_calculated_insights(segment_api_name: str)`: Fetches associated Calculated Insights (`.cio` objects, SQL statements, measures, and dimensions).
4. `get_segment_dmo_info(segment_api_name: str)`: Fetches involved DMOs/DLOs (`.dlm`/`.dlo` objects), entity relationships, and key mapping rules.
5. `get_segment_identity_resolution(segment_api_name: str)`: Fetches match rules, reconciliation rulesets, and source object mappings.
6. `get_segment_sample_data(segment_api_name: str, limit: int = 10)`: Fetches the first 10 rows of sample data returned by executing the segment preview query.

---

### Component C: Parallel Sub-Report & Agentic Analyzer (`app/ai/segment_analyzer.py` & `app/ai/prompts.py`)

#### Prompts Structure (`app/ai/prompts.py`):
- `CI_ANALYSIS_SYSTEM_PROMPT` & `CI_USER_PROMPT_TEMPLATE`: Prompt designed to return JSON with `summary_markdown`, `mermaid_diagram_needed` (`true`/`false`), and metric breakdowns.
- `DMO_ANALYSIS_SYSTEM_PROMPT` & `DMO_USER_PROMPT_TEMPLATE`: Prompt designed to return JSON with `summary_markdown`, `mermaid_diagram_needed` (`true`/`false`), and ERD details.
- `IR_ANALYSIS_SYSTEM_PROMPT` & `IR_USER_PROMPT_TEMPLATE`: Prompt designed to return JSON with `summary_markdown`, `mermaid_diagram_needed` (`true`/`false`), and matching/reconciliation flow details.
- `SEGMENT_MASTER_SYSTEM_PROMPT` & `SEGMENT_MASTER_USER_PROMPT_TEMPLATE`: Prompt accepting CI, DMO, IR summaries, query definition, and 10 sample rows to output master narrative and key operational insights.
- `SEGMENT_MERMAID_SYSTEM_PROMPT` & `SEGMENT_MERMAID_USER_PROMPT_TEMPLATE`: Specialized prompts for generating valid Mermaid flowchart code for each pass.

#### Agentic Looping & Mermaid Validation:
Each sub-analyzer and master analyzer utilizes `validate_mermaid_with_cli` from `app/ai/validate_mermaid.py`:
- **Attempt 1..3**: If `mermaid_diagram_needed` is `True`, prompt LLM for Mermaid code.
- **CLI Check**: Execute `mmdc` validator.
- **Exit Clause 1**: Valid syntax -> Exit loop and return clean code.
- **Exit Clause 2**: Max retries reached (3) -> Apply `sanitize_mermaid_code()` fallback and return.

#### Parallel Execution Control (`asyncio.gather`):
```python
# Concurrently trigger sub-report analyses for CI, DMO, and IR
ci_task = self._analyze_calculated_insights(segment_data["ci_info"])
dmo_task = self._analyze_dmo_relationships(segment_data["dmo_info"])
ir_task = self._analyze_identity_resolution(segment_data["ir_info"])

ci_result, dmo_result, ir_result = await asyncio.gather(
    ci_task, dmo_task, ir_task
)
```

---

### Component D: Multi-Document Storage Manager (`app/storage/segment_md_storage.py`)
- Directory layout: `storage/segments/{segment_api_name}/`
  - `ci.md`: Calculated Insights Audit Sub-Report
  - `dmo.md`: Data Model Objects Audit Sub-Report
  - `ir.md`: Identity Resolution Audit Sub-Report
  - `segment_audit.md`: Master Segment Audit Report (contains metadata frontmatter, links/summaries of sub-reports, sample data table, and master Mermaid diagram).
- Functions:
  - `save_segment_bundle(...)`: Writes all 4 `.md` files atomically.
  - `load_segment_bundle(segment_api_name)`: Loads cached `.md` files and validates local disk existence.

---

### Component E: API Layer & DTOs (`app/api/routes/segments.py` & `app/api/models/responses.py`)

#### Response Models (`app/api/models/responses.py`):
```python
class SubReportDetail(BaseModel):
    summary_markdown: str
    mermaid_diagram_needed: bool
    mermaid_diagram: Optional[str] = None
    storage_path: Optional[str] = None

class SegmentAnalysisResponse(BaseModel):
    segment_api_name: str
    segment_label: str
    target_dmo: str
    total_member_count: int
    segment_query: str
    sample_data_rows: List[Dict[str, Any]]
    
    # Sub-reports
    calculated_insights_report: SubReportDetail
    dmo_report: SubReportDetail
    identity_resolution_report: SubReportDetail
    
    # Master Audit Report
    summary_markdown: str
    mermaid_diagram: str
    mermaid_code: str
    key_insights: List[str]
    
    # Audit Metadata
    org_url: str
    is_cached: bool
    storage_path: str
    model_used: str
    tokens_used: int
    processing_time_ms: int
```

#### API Routes (`app/api/routes/segments.py`):
- `GET /api/v1/segments`: Returns list of segments with DB cache status.
- `POST /api/v1/segments/{segment_api_name}/analyze`: Executes full 4-stage parallel analysis pipeline.
- `GET /api/v1/segments/{segment_api_name}/markdown`: Returns raw master markdown file.
- `GET /api/v1/segments/{segment_api_name}/status`: Returns audit status and download count.
- `POST /api/v1/segments/{segment_api_name}/download`: Renders and streams downloadable PDF documentation.

---

## 3. Verification & Testing Strategy

1. **Async Concurrency & Parallel Execution**:
   - Verify with timestamp tracing that CI, DMO, and IR tasks run simultaneously in parallel via `asyncio.gather`.
2. **Conditional Mermaid & Exit Clause Validation**:
   - Verify that when `mermaid_diagram_needed` is `false`, second LLM call for that sub-report is skipped.
   - Verify that when `mermaid_diagram_needed` is `true`, the Agentic Loop triggers and validates syntax using `validate_mermaid_with_cli`.
3. **Sample Data & Query Context Integration**:
   - Verify that the first 10 sample data rows and query logic are embedded cleanly into the Master `.md` file.
4. **Cache & Fallback Verification**:
   - Test 3-condition cache matching (API name, Org URL, file readability).
   - Test fallback behavior (Gemini -> Groq -> Mock engine).

---

## 4. Implementation Steps Summary

1. **Step 1: Database Models & Schemas**: Add `Segment` & `SegmentDownload` to `app/db/models.py` and implement `SegmentRepository`.
2. **Step 2: Salesforce Data Cloud Client Extension**: Implement Segment, CI, DMO, IR, and sample data fetch methods in `app/salesforce/client.py` with mock fallbacks.
3. **Step 3: AI Prompts & Segment Analyzer Engine**: Create `app/ai/segment_analyzer.py` and extend `app/ai/prompts.py` for sub-reports, conditional Mermaid generation, and master aggregation.
4. **Step 4: Storage Manager**: Create `app/storage/segment_md_storage.py` for handling multi-file `.md` storage.
5. **Step 5: API Routes & Response Schemas**: Add `SegmentAnalysisResponse` DTOs and create `app/api/routes/segments.py`, registering the router in `app/main.py`.
