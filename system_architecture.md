# System Architecture — Salesforce Flow Documenter Backend
**Version:** 1.0.0-POC  
**Last Updated:** 2026-08-06  
**Author:** Engineering Team  
**Environment:** Modal (serverless) + Neon (PostgreSQL) + Salesforce (Tooling API) + Google AI Studio (Gemini)

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [High-Level Architecture](#2-high-level-architecture)
3. [Technology Stack](#3-technology-stack)
4. [Component Architecture](#4-component-architecture)
   - 4.1 [API Layer — FastAPI](#41-api-layer--fastapi)
   - 4.2 [Salesforce Integration Layer](#42-salesforce-integration-layer)
   - 4.3 [AI Reasoning Pipeline](#43-ai-reasoning-pipeline)
   - 4.4 [PDF Generation Engine](#44-pdf-generation-engine)
   - 4.5 [Database Layer — Neon PostgreSQL](#45-database-layer--neon-postgresql)
   - 4.6 [Modal Hosting Layer](#46-modal-hosting-layer)
5. [API Contract](#5-api-contract)
6. [Database Schema](#6-database-schema)
7. [Data Flow Sequences](#7-data-flow-sequences)
   - 7.1 [List Flows](#71-list-flows-sequence)
   - 7.2 [Analyze Flow](#72-analyze-flow-sequence)
   - 7.3 [Download PDF](#73-download-pdf-sequence)
8. [LLM Prompt Architecture](#8-llm-prompt-architecture)
9. [PDF Generation Pipeline](#9-pdf-generation-pipeline)
10. [Configuration & Secrets Management](#10-configuration--secrets-management)
11. [Error Handling & Resilience](#11-error-handling--resilience)
12. [Security Model](#12-security-model)
13. [Performance Characteristics](#13-performance-characteristics)
14. [Project File Structure](#14-project-file-structure)
15. [Deployment Topology](#15-deployment-topology)
16. [Scalability & Future Considerations](#16-scalability--future-considerations)

---

## 1. Executive Summary

The **Salesforce Flow Documenter** is a serverless backend API that bridges three domains:

- **Salesforce** — source of truth for Flow metadata (via Tooling API)
- **AI Reasoning** — LLM-powered analysis that converts raw Flow XML into structured human-readable documentation
- **Document Generation** — Markdown + Mermaid diagram → styled PDF output

The system is built as a **stateless, async FastAPI application** deployed on **Modal.com's serverless platform**. It uses **Neon PostgreSQL** as the only stateful component — tracking download history per flow. All heavy computation (LLM calls, PDF rendering with Playwright/Chromium) runs in Modal's cloud containers with no infrastructure management required.

**Core Design Principles:**
- **Async-first** — every I/O operation (Salesforce API, LLM API, DB, PDF render) is non-blocking
- **Stateless API** — no session state; every request is self-contained
- **Fail-gracefully** — LLM fallback chain, structured error responses, no silent failures
- **Secret-zero** — no credentials in code or version control; all secrets via Modal's secret manager

---

## 2. High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        CLIENT LAYER                              │
│         (Postman / curl / Future Frontend / CI Pipeline)         │
└─────────────────────┬───────────────────────────────────────────┘
                      │  HTTPS (REST JSON / Binary PDF)
                      ▼
┌─────────────────────────────────────────────────────────────────┐
│                    MODAL.COM — SERVERLESS CONTAINER              │
│                                                                   │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │                   FASTAPI APPLICATION                     │   │
│  │                                                           │   │
│  │  ┌─────────────┐  ┌──────────────┐  ┌────────────────┐  │   │
│  │  │  /flows     │  │ /flows/{id}  │  │ /flows/{id}    │  │   │
│  │  │  GET        │  │ /analyze     │  │ /download      │  │   │
│  │  │  (list)     │  │ POST         │  │ POST (PDF)     │  │   │
│  │  └──────┬──────┘  └──────┬───────┘  └───────┬────────┘  │   │
│  │         │                │                   │           │   │
│  │  ┌──────▼──────────────────────────────────▼──────────┐  │   │
│  │  │              SERVICE ORCHESTRATOR                   │  │   │
│  │  │         (coordinates all downstream calls)          │  │   │
│  │  └──────┬──────────────┬────────────────┬─────────────┘  │   │
│  │         │              │                │                 │   │
│  │  ┌──────▼──────┐ ┌─────▼──────┐ ┌──────▼──────┐         │   │
│  │  │ Salesforce  │ │    LLM     │ │    PDF      │         │   │
│  │  │   Client    │ │  Analyzer  │ │  Generator  │         │   │
│  │  └──────┬──────┘ └─────┬──────┘ └──────┬──────┘         │   │
│  │         │              │                │                 │   │
│  │  ┌──────▼──────────────────────────────▼──────────┐      │   │
│  │  │              DATABASE REPOSITORY                │      │   │
│  │  │           (async SQLAlchemy + asyncpg)          │      │   │
│  │  └─────────────────────────────────────────────────┘      │   │
│  └──────────────────────────────────────────────────────────┘   │
│                                                                   │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │         PLAYWRIGHT / CHROMIUM (bundled in image)         │    │
│  │          Headless browser for Mermaid → PNG render        │    │
│  └─────────────────────────────────────────────────────────┘    │
└──────────┬────────────────┬──────────────────┬──────────────────┘
           │                │                  │
           ▼                ▼                  ▼
┌──────────────┐  ┌─────────────────┐  ┌─────────────────────────┐
│  SALESFORCE  │  │  GOOGLE GEMINI  │  │      NEON POSTGRESQL     │
│  Tooling API │  │   2.0 Flash API │  │  (Serverless Postgres)   │
│  (Flow XML)  │  │   + Groq Llama  │  │  Track download history  │
│              │  │   (fallback)    │  │                          │
└──────────────┘  └─────────────────┘  └─────────────────────────┘
```

---

## 3. Technology Stack

| Layer | Technology | Justification |
|-------|-----------|---------------|
| **API Framework** | FastAPI 0.115+ | Async-native, auto OpenAPI docs, Pydantic validation, high performance |
| **Python Runtime** | Python 3.12 | Latest stable, best async support, type hint improvements |
| **Hosting** | Modal.com (serverless) | Free tier ($30/mo credits), auto-scaling, secrets management, Playwright support |
| **HTTP Client** | `httpx` (async) | Async-native, connection pooling, timeout control, used for SF + LLM APIs |
| **Primary LLM** | Google Gemini 2.0 Flash | Free tier, 1M token context window (handles large Flow XML), strong reasoning |
| **Fallback LLM** | Groq — Llama 3.3 70B | Free tier, ultra-fast inference, OpenAI-compatible API |
| **Database** | Neon PostgreSQL (serverless) | Free tier, serverless (scales to zero), standard SQL, HTTP-compatible |
| **DB Driver** | `asyncpg` | Fastest async PostgreSQL driver for Python |
| **ORM** | SQLAlchemy 2.0 (async) | Async ORM support, Alembic migrations, type-safe queries |
| **PDF Generation** | WeasyPrint | CSS-based PDF, renders HTML/Markdown to professional PDF |
| **Mermaid Rendering** | Playwright + Chromium | Headless browser to render Mermaid JS diagrams → PNG images for PDF embed |
| **Markdown Processing** | `markdown` + `Pygments` | Convert LLM Markdown output → styled HTML for WeasyPrint |
| **Config Management** | Pydantic Settings | Type-safe env var loading, `.env` support for local dev |
| **Salesforce Auth** | OAuth 2.0 Username-Password | Simplest backend-to-backend auth, no redirect needed |
| **Salesforce API** | Tooling API v62.0 | Synchronous, JSON-native, ideal for single Flow retrieval |

---

## 4. Component Architecture

### 4.1 API Layer — FastAPI

The FastAPI application is the central orchestrator. It is mounted on Modal via `@modal.asgi_app()`.

**Routing Structure:**
```
/api/v1/
├── health                        GET   → system health check
├── flows                         GET   → list all flows + download status
├── flows/{flow_api_name}
│   ├── analyze                   POST  → run LLM analysis, return MD + Mermaid
│   ├── download                  POST  → generate PDF, record download
│   └── status                    GET   → download history for this flow
└── /docs                                → Auto-generated Swagger UI (FastAPI default)
```

**Middleware Stack (applied in order):**
```
Request → [CORS Middleware] → [Request Logger] → [Exception Handler] → [Route Handler]
```

1. **CORS Middleware** — `CORSMiddleware` with configurable origins (wildcard for POC)
2. **Request Logger** — logs method, path, status code, duration (via `time.perf_counter`)
3. **Global Exception Handler** — catches unhandled exceptions, returns RFC 7807 Problem Detail JSON

**Pydantic Request/Response Models:**

```python
# Response: GET /flows
class FlowItem(BaseModel):
    flow_id: str
    api_name: str
    label: str
    process_type: str          # Flow, AutoLaunchedFlow, etc.
    status: str                # Active / Inactive / Draft
    downloaded: bool
    download_count: int
    last_downloaded_at: datetime | None

class FlowListResponse(BaseModel):
    total: int
    flows: list[FlowItem]

# Response: POST /flows/{name}/analyze
class FlowAnalysisResponse(BaseModel):
    flow_api_name: str
    summary_markdown: str      # LLM-generated explanation
    mermaid_diagram: str       # Raw Mermaid.js code string
    key_steps: list[str]       # Bullet-point decision points
    model_used: str            # "gemini-2.0-flash" or "llama-3.3-70b-versatile"
    tokens_used: int
    processing_time_ms: int

# Response: POST /flows/{name}/download
# → StreamingResponse(application/pdf) with headers:
#   Content-Disposition: attachment; filename="FlowName_documentation.pdf"

# Response: GET /flows/{name}/status
class FlowStatusResponse(BaseModel):
    flow_api_name: str
    downloaded: bool
    download_count: int
    first_downloaded_at: datetime | None
    last_downloaded_at: datetime | None
```

**Lifespan Context Manager:**
```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: initialize DB connection pool, warm Salesforce token
    await db.connect()
    await sf_client.authenticate()
    yield
    # Shutdown: close DB pool, close httpx clients
    await db.disconnect()
    await sf_client.close()
```

---

### 4.2 Salesforce Integration Layer

**File:** `app/salesforce/client.py`

The `SalesforceClient` is a singleton `httpx.AsyncClient` wrapper that manages the OAuth token lifecycle and provides typed methods for the Tooling API.

**Authentication Flow:**

```
POST https://nurontechnologieslimited.my.salesforce.com/services/oauth2/token
Content-Type: application/x-www-form-urlencoded

grant_type=password
client_id={SF_CLIENT_ID}
client_secret={SF_CLIENT_SECRET}
username={SF_USERNAME}
password={SF_PASSWORD}

← 200 OK
{
  "access_token": "00D...",
  "instance_url": "https://nurontechnologieslimited.my.salesforce.com",
  "token_type": "Bearer",
  "issued_at": "1722...",
  "id": "https://login.salesforce.com/id/..."
}
```

**Token Management:**
- Token cached in memory on the `SalesforceClient` instance
- `issued_at` stored; token auto-refreshes after **110 minutes** (SF tokens expire at 2 hours by default)
- Re-authentication triggered on `401 Unauthorized` responses (defensive refresh)
- All API calls include `Authorization: Bearer {access_token}` header

**Key Methods:**

```python
class SalesforceClient:
    async def authenticate(self) -> None
    async def list_flows(self, status_filter: str = "all") -> list[dict]
    async def get_flow_definition(self, flow_api_name: str) -> dict
    async def get_flow_xml(self, flow_id: str) -> str
    async def _refresh_if_expired(self) -> None
    async def _request(self, method, path, **kwargs) -> httpx.Response
```

**`list_flows` — SOQL via Tooling API:**
```
GET /services/data/v62.0/tooling/query
    ?q=SELECT+Id,ApiName,Label,ProcessType,Status,LastModifiedDate,
         Description+FROM+FlowDefinition+ORDER+BY+Label+ASC+LIMIT+200
```

Returns `FlowDefinition` records — the metadata shell (not the XML). This is fast and gives us all flows in one call.

**`get_flow_xml` — Fetch Raw XML:**
```
GET /services/data/v62.0/tooling/sobjects/Flow/{flowId}
Accept: application/xml
```

Returns the full Salesforce Flow XML (`.flow` format). For complex flows this can be 50–500KB of XML.

**`get_flow_definition` — Resolve API Name → Flow ID:**
```
GET /services/data/v62.0/tooling/query
    ?q=SELECT+Id,ApiName,ActiveVersionId+FROM+FlowDefinition
       +WHERE+ApiName='{flow_api_name}'+LIMIT+1
```

---

### 4.3 AI Reasoning Pipeline

**File:** `app/ai/analyzer.py`

The reasoning pipeline is a **waterfall with fallback**:

```
FlowAnalyzer.analyze(flow_xml)
     │
     ├─▶ [Primary] Google Gemini 2.0 Flash
     │        │
     │        ├─ Success → parse JSON → return FlowAnalysis
     │        │
     │        └─ RateLimitError / APIError
     │                  │
     │                  └─▶ [Fallback] Groq Llama 3.3 70B
     │                           │
     │                           ├─ Success → parse JSON → return FlowAnalysis
     │                           │
     │                           └─ Error → raise AnalysisError (500)
     │
     └─▶ FlowAnalysis(summary_markdown, mermaid_diagram, key_steps, model_used, tokens_used)
```

**XML Pre-processing (before LLM):**

Large Salesforce Flow XMLs (>100KB) are pre-processed to reduce token usage:
1. Parse XML with `xml.etree.ElementTree`
2. Extract key structural elements: `<processMetadataValues>`, `<decisions>`, `<assignments>`, `<loops>`, `<screens>`, `<actionCalls>`, `<recordLookups>`, `<recordCreates>`, `<recordUpdates>`, `<recordDeletes>`
3. Strip redundant namespace declarations and empty optional fields
4. If still >80K tokens (~320KB), apply **section summarization**: first pass summarizes each major section, second pass synthesizes the full analysis

**Output Parsing:**

The LLM is prompted to return a structured JSON block. A regex/JSON extractor pulls the JSON from the response (handles models that wrap JSON in markdown code fences):

```python
def extract_json_from_response(text: str) -> dict:
    # Try: direct JSON parse
    # Try: extract ```json ... ``` block
    # Try: extract first { ... } object
    # Fallback: return partial structure with raw text
```

---

### 4.4 PDF Generation Engine

**File:** `app/pdf/generator.py`

The PDF generation pipeline is a **5-stage sequential process:**

```
Stage 1: MERMAID RENDER
  mermaid_code ──▶ Playwright (Chromium headless) ──▶ PNG bytes
         │
         └── [if Playwright fails] ──▶ SVG text fallback (plain code block)

Stage 2: MARKDOWN → HTML
  summary_markdown ──▶ python-markdown (extensions: tables, fenced_code, toc) ──▶ HTML string

Stage 3: HTML ASSEMBLY
  [CSS Template] + [Header HTML] + [Summary HTML] + [Mermaid PNG embed (base64)] 
  + [Key Steps HTML] + [Footer HTML] ──▶ Full HTML document

Stage 4: HTML → PDF
  Full HTML ──▶ WeasyPrint ──▶ PDF bytes (in-memory, no temp files)

Stage 5: RETURN
  PDF bytes ──▶ FastAPI StreamingResponse (application/pdf)
```

**Mermaid Rendering via Playwright:**
```python
async def render_mermaid_to_png(mermaid_code: str) -> bytes:
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page()
        # Load mermaid.js from CDN via data URL HTML
        html = f"""
        <html><body>
        <div class="mermaid">{mermaid_code}</div>
        <script src="https://cdn.jsdelivr.net/npm/mermaid/dist/mermaid.min.js"></script>
        <script>mermaid.initialize({{startOnLoad:true}});</script>
        </body></html>
        """
        await page.set_content(html)
        await page.wait_for_selector(".mermaid svg")
        element = await page.query_selector(".mermaid")
        png_bytes = await element.screenshot(type="png")
        await browser.close()
        return png_bytes
```

**PDF CSS Design:**
- Professional document layout (A4 / Letter)
- Header: flow label in large bold, generation timestamp, horizontal rule
- Body: 12pt Georgia serif for readability, syntax-highlighted code blocks via Pygments
- Mermaid diagram: centered, max-width 100%, bordered figure with caption
- Footer: page numbers, "Generated by Flow Documenter POC — {date}"
- Section dividers: light gray horizontal rules

---

### 4.5 Database Layer — Neon PostgreSQL

**File:** `app/db/database.py`

**Connection Architecture:**
- Async SQLAlchemy engine with `asyncpg` driver
- Connection pool: min 1, max 5 connections (appropriate for serverless)
- `pool_pre_ping=True` — validates connections before use (critical for Neon's serverless cold starts)
- `pool_recycle=300` — recycle connections every 5 minutes to avoid Neon's idle timeout

**Tables:**

```sql
-- Flow registry: one row per unique Salesforce flow
CREATE TABLE flows (
    id                   SERIAL PRIMARY KEY,
    flow_api_name        TEXT UNIQUE NOT NULL,
    flow_label           TEXT,
    process_type         TEXT,                          -- Flow, AutoLaunchedFlow, etc.
    salesforce_flow_id   TEXT,                          -- Salesforce internal ID
    is_active            BOOLEAN DEFAULT TRUE,
    created_at           TIMESTAMPTZ DEFAULT NOW(),
    updated_at           TIMESTAMPTZ DEFAULT NOW()
);

-- Download log: one row per download event
CREATE TABLE flow_downloads (
    id               SERIAL PRIMARY KEY,
    flow_api_name    TEXT NOT NULL REFERENCES flows(flow_api_name),
    downloaded_at    TIMESTAMPTZ DEFAULT NOW(),
    model_used       TEXT,                              -- which LLM generated this
    pdf_size_bytes   INT,
    processing_ms    INT                                -- total generation time
);

-- Aggregated view: fast lookup for download status
CREATE VIEW flow_download_summary AS
SELECT
    f.flow_api_name,
    f.flow_label,
    f.process_type,
    f.is_active,
    COUNT(d.id)             AS download_count,
    MIN(d.downloaded_at)    AS first_downloaded_at,
    MAX(d.downloaded_at)    AS last_downloaded_at,
    CASE WHEN COUNT(d.id) > 0 THEN TRUE ELSE FALSE END AS downloaded
FROM flows f
LEFT JOIN flow_downloads d ON f.flow_api_name = d.flow_api_name
GROUP BY f.flow_api_name, f.flow_label, f.process_type, f.is_active;
```

**Repository Pattern:**
```python
class FlowRepository:
    async def upsert_flow(self, flow_api_name, flow_label, process_type, sf_id) -> None
    async def record_download(self, flow_api_name, model_used, pdf_size, processing_ms) -> None
    async def get_download_summary(self, flow_api_name) -> FlowDownloadSummary | None
    async def get_all_download_summaries(self) -> list[FlowDownloadSummary]
    async def bulk_upsert_flows(self, flows: list[dict]) -> None
```

---

### 4.6 Modal Hosting Layer

**File:** `modal_app.py`

**Container Image Build:**
```python
image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install_from_requirements("requirements.txt")
    .run_commands(
        "playwright install chromium",
        "playwright install-deps chromium",
    )
    # Chromium binary is baked into the image at build time
    # Cold start overhead: ~10-15s (first request only)
    # Warm requests: ~100-300ms overhead
)
```

**Function Configuration:**
```python
@app.function(
    image=image,
    secrets=[
        modal.Secret.from_name("salesforce-secrets"),
        modal.Secret.from_name("llm-secrets"),
        modal.Secret.from_name("database-secrets"),
    ],
    timeout=300,          # 5 min max per request (PDF generation can be slow)
    allow_concurrent_inputs=10,   # handle 10 concurrent requests per container
    min_containers=0,     # scale to zero when idle (free tier friendly)
)
@modal.asgi_app()
def fastapi_app():
    return web_app
```

**Deployment Commands:**
```bash
# Local dev (hot reload, temporary public URL):
modal serve modal_app.py

# Production deploy (persistent URL, auto-scaling):
modal deploy modal_app.py
# → https://YOUR-USERNAME--sf-flow-documenter-fastapi-app.modal.run
```

---

## 5. API Contract

### `GET /api/v1/health`
```json
// 200 OK
{
  "status": "healthy",
  "salesforce_connected": true,
  "database_connected": true,
  "timestamp": "2026-08-06T03:50:00Z"
}
```

---

### `GET /api/v1/flows`
**Query params:** `?status=active|inactive|all` (default: `all`)

```json
// 200 OK
{
  "total": 42,
  "flows": [
    {
      "flow_id": "301DS00000XXXXX",
      "api_name": "Account_Onboarding_Flow",
      "label": "Account Onboarding Flow",
      "process_type": "Flow",
      "status": "Active",
      "downloaded": true,
      "download_count": 3,
      "last_downloaded_at": "2026-08-06T03:45:00Z"
    },
    {
      "flow_id": "301DS00000YYYYY",
      "api_name": "Lead_Qualification_AutoFlow",
      "label": "Lead Qualification",
      "process_type": "AutoLaunchedFlow",
      "status": "Active",
      "downloaded": false,
      "download_count": 0,
      "last_downloaded_at": null
    }
  ]
}
```

---

### `POST /api/v1/flows/{flow_api_name}/analyze`
**Path param:** `flow_api_name` — the Salesforce API name (e.g., `Account_Onboarding_Flow`)

```json
// 200 OK
{
  "flow_api_name": "Account_Onboarding_Flow",
  "summary_markdown": "## Account Onboarding Flow\n\nThis flow is triggered when...",
  "mermaid_diagram": "flowchart LR\n  A[Start] --> B{Account Type?}\n  B -->|Enterprise| C[...]",
  "key_steps": [
    "Checks Account Type field to determine onboarding path",
    "Sends welcome email via Account_Welcome_Email template",
    "Creates related Onboarding_Task__c records (3 total)",
    "Updates Account.Onboarding_Status__c to 'In Progress'"
  ],
  "model_used": "gemini-2.0-flash",
  "tokens_used": 4821,
  "processing_time_ms": 3420
}
```

**Error Responses:**
```json
// 404 — Flow not found in Salesforce
{ "detail": "Flow 'XYZ' not found in Salesforce org" }

// 422 — LLM returned unparseable output
{ "detail": "LLM analysis failed: could not parse structured output after 3 attempts" }

// 503 — Both LLM providers unavailable
{ "detail": "All LLM providers are currently unavailable. Retry after 60 seconds." }
```

---

### `POST /api/v1/flows/{flow_api_name}/download`

Returns a binary PDF file.

```
HTTP/1.1 200 OK
Content-Type: application/pdf
Content-Disposition: attachment; filename="Account_Onboarding_Flow_documentation.pdf"
X-Flow-Api-Name: Account_Onboarding_Flow
X-Model-Used: gemini-2.0-flash
X-Processing-Time-Ms: 7340
X-Download-Count: 4
```

---

### `GET /api/v1/flows/{flow_api_name}/status`
```json
// 200 OK
{
  "flow_api_name": "Account_Onboarding_Flow",
  "downloaded": true,
  "download_count": 4,
  "first_downloaded_at": "2026-08-05T10:00:00Z",
  "last_downloaded_at": "2026-08-06T03:45:00Z"
}
```

---

## 6. Database Schema

```sql
-- ============================================================
-- SCHEMA: flow_documenter
-- Database: Neon PostgreSQL (serverless)
-- ============================================================

-- Enable timezone-aware timestamps
SET timezone = 'UTC';

-- ── Table: flows ────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS flows (
    id                   SERIAL PRIMARY KEY,
    flow_api_name        TEXT UNIQUE NOT NULL,
    flow_label           TEXT,
    process_type         TEXT,
    salesforce_flow_id   TEXT,
    is_active            BOOLEAN DEFAULT TRUE,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_flows_api_name ON flows(flow_api_name);
CREATE INDEX idx_flows_is_active ON flows(is_active);

-- Auto-update updated_at on row change
CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER flows_updated_at
    BEFORE UPDATE ON flows
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

-- ── Table: flow_downloads ────────────────────────────────────
CREATE TABLE IF NOT EXISTS flow_downloads (
    id               SERIAL PRIMARY KEY,
    flow_api_name    TEXT NOT NULL,
    downloaded_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    model_used       TEXT,
    pdf_size_bytes   INT,
    processing_ms    INT,

    CONSTRAINT fk_flow
        FOREIGN KEY (flow_api_name)
        REFERENCES flows(flow_api_name)
        ON DELETE CASCADE
);

CREATE INDEX idx_downloads_api_name ON flow_downloads(flow_api_name);
CREATE INDEX idx_downloads_downloaded_at ON flow_downloads(downloaded_at DESC);

-- ── View: flow_download_summary ──────────────────────────────
CREATE OR REPLACE VIEW flow_download_summary AS
SELECT
    f.flow_api_name,
    f.flow_label,
    f.process_type,
    f.is_active,
    f.salesforce_flow_id,
    COUNT(d.id)::INT                  AS download_count,
    MIN(d.downloaded_at)              AS first_downloaded_at,
    MAX(d.downloaded_at)              AS last_downloaded_at,
    (COUNT(d.id) > 0)                 AS downloaded
FROM flows f
LEFT JOIN flow_downloads d ON f.flow_api_name = d.flow_api_name
GROUP BY
    f.flow_api_name, f.flow_label,
    f.process_type, f.is_active, f.salesforce_flow_id;
```

---

## 7. Data Flow Sequences

### 7.1 List Flows Sequence

```
Client                FastAPI              SalesforceClient        Neon DB
  │                      │                       │                    │
  │  GET /flows           │                       │                    │
  │──────────────────────▶│                       │                    │
  │                       │ authenticate()        │                    │
  │                       │──────────────────────▶│                    │
  │                       │                       │ POST /oauth2/token │
  │                       │                       │──────────────────▶ │(Salesforce)
  │                       │ ◀─ access_token ──────│                    │
  │                       │                       │                    │
  │                       │ list_flows()           │                    │
  │                       │──────────────────────▶│                    │
  │                       │                       │ GET /tooling/query  │
  │                       │                       │──────────────────▶ │(Salesforce)
  │                       │ ◀─ [FlowDefinition] ──│                    │
  │                       │                       │                    │
  │                       │ bulk_upsert_flows()                        │
  │                       │──────────────────────────────────────────▶│
  │                       │ get_all_download_summaries()               │
  │                       │──────────────────────────────────────────▶│
  │                       │ ◀────── [FlowDownloadSummary] ────────────│
  │                       │                                            │
  │  ◀── FlowListResponse ─│
  │      (merged SF + DB)  │
```

### 7.2 Analyze Flow Sequence

```
Client           FastAPI         SalesforceClient    FlowAnalyzer      Neon DB
  │                │                    │                  │               │
  │ POST /analyze  │                    │                  │               │
  │───────────────▶│                    │                  │               │
  │                │ get_flow_definition(api_name)         │               │
  │                │───────────────────▶│                  │               │
  │                │ ◀── {flow_id} ─────│                  │               │
  │                │ get_flow_xml(flow_id)                 │               │
  │                │───────────────────▶│                  │               │
  │                │ ◀── XML string ────│                  │               │
  │                │                    │                  │               │
  │                │ analyze(xml)                          │               │
  │                │──────────────────────────────────────▶│               │
  │                │                    │    Gemini 2.0 Flash API call      │
  │                │                    │                  │──────────────▶(Gemini)
  │                │                    │    ◀─ JSON response ──────────── │
  │                │                    │                  │               │
  │                │ ◀─ FlowAnalysis ───────────────────── │               │
  │                │                    │                  │               │
  │ ◀── 200 OK ────│                    │                  │               │
  │   (MD+Mermaid) │                    │                  │               │
```

### 7.3 Download PDF Sequence

```
Client        FastAPI     SalesforceClient  FlowAnalyzer  PDFGenerator    Neon DB
  │               │               │               │              │             │
  │ POST /download│               │               │              │             │
  │──────────────▶│               │               │              │             │
  │               │ [Fetch XML]   │               │              │             │
  │               │──────────────▶│               │              │             │
  │               │ ◀── XML ──────│               │              │             │
  │               │               │               │              │             │
  │               │ [Analyze]     │               │              │             │
  │               │───────────────────────────────▶              │             │
  │               │ ◀── FlowAnalysis ─────────────│              │             │
  │               │               │               │              │             │
  │               │ [Generate PDF]│               │              │             │
  │               │──────────────────────────────────────────────▶            │
  │               │               │    Playwright renders Mermaid → PNG       │
  │               │               │    WeasyPrint renders HTML → PDF          │
  │               │ ◀── PDF bytes ────────────────────────────── │             │
  │               │               │               │              │             │
  │               │ [Record download]             │              │             │
  │               │──────────────────────────────────────────────────────────▶│
  │               │ ◀── OK ──────────────────────────────────────────────────│
  │               │               │               │              │             │
  │ ◀─ PDF file ──│               │               │              │             │
```

---

## 8. LLM Prompt Architecture

### System Prompt
```
You are an expert Salesforce developer and solution architect with deep knowledge of 
Salesforce Flow Builder, Process Builder, and automation patterns.

Your task is to analyze a Salesforce Flow XML definition and produce structured 
documentation that is useful for both technical and business stakeholders.

You must return ONLY a valid JSON object (no markdown fences, no explanation outside 
the JSON) with exactly these keys:
- "summary": A comprehensive Markdown explanation of what the flow does, how it is 
  triggered, what decisions it makes, and what outcomes it produces. Use headers, 
  bullet points, and emphasis for readability. Minimum 300 words.
- "mermaid": A valid Mermaid.js flowchart diagram (flowchart LR format) that visually 
  represents the flow's logic. Use descriptive node labels. Must render without errors.
- "key_steps": An array of 5-10 strings, each describing a critical decision point, 
  action, or outcome in plain English.

Rules:
- Be precise and factual — only describe what is actually in the XML
- Use business-friendly language in the summary (avoid raw XML terms)
- Ensure the Mermaid diagram is syntactically valid
- If the flow is complex, focus on the main execution path and note branches
```

### User Prompt Template
```
Analyze the following Salesforce Flow XML and produce the documentation JSON:

Flow API Name: {flow_api_name}
Flow Label: {flow_label}
Flow Type: {process_type}

XML Definition:
{flow_xml}
```

### JSON Response Schema (enforced via prompt)
```json
{
  "summary": "## Flow Name\n\n...",
  "mermaid": "flowchart LR\n  A[Trigger] --> B{Decision}\n ...",
  "key_steps": [
    "Triggered when a new Account is created",
    "Checks if Account.Type equals 'Enterprise'",
    "..."
  ]
}
```

### Gemini API Call
```python
import google.generativeai as genai

genai.configure(api_key=settings.GEMINI_API_KEY)
model = genai.GenerativeModel(
    model_name="gemini-2.0-flash",
    generation_config=genai.GenerationConfig(
        response_mime_type="application/json",   # enforce JSON output
        temperature=0.2,                          # low temp = consistent structured output
        max_output_tokens=8192,
    )
)
response = await model.generate_content_async([system_prompt, user_prompt])
```

### Groq Fallback Call (OpenAI-compatible)
```python
from openai import AsyncOpenAI

groq_client = AsyncOpenAI(
    api_key=settings.GROQ_API_KEY,
    base_url="https://api.groq.com/openai/v1"
)
response = await groq_client.chat.completions.create(
    model="llama-3.3-70b-versatile",
    messages=[
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt}
    ],
    temperature=0.2,
    response_format={"type": "json_object"},
    max_tokens=8192,
)
```

---

## 9. PDF Generation Pipeline

### PDF Template Structure (HTML)
```
┌──────────────────────────────────────────────────────┐
│  [HEADER]                                             │
│  ╔════════════════════════════════════════════════╗   │
│  ║  Flow Documenter POC                           ║   │
│  ║  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━  ║   │
│  ║  Flow: Account Onboarding Flow                 ║   │
│  ║  Generated: 2026-08-06 03:50 UTC               ║   │
│  ╚════════════════════════════════════════════════╝   │
│                                                       │
│  [SECTION 1: SUMMARY]                                 │
│  ## Account Onboarding Flow                           │
│  This flow is triggered when...                       │
│  (Rendered Markdown with headers, bullets, bold)      │
│                                                       │
│  [SECTION 2: FLOW DIAGRAM]                            │
│  ┌────────────────────────────────────────────────┐   │
│  │         [Mermaid PNG Image — rendered]          │   │
│  └────────────────────────────────────────────────┘   │
│  Figure 1: Visual flow diagram (also at mermaid.live) │
│                                                       │
│  [SECTION 3: KEY DECISION POINTS]                     │
│  • Triggered when a new Account is created            │
│  • Checks Account.Type equals 'Enterprise'            │
│  • ...                                                │
│                                                       │
│  [FOOTER]                                             │
│  Generated by Flow Documenter POC | Page 1 of N       │
└──────────────────────────────────────────────────────┘
```

---

## 10. Configuration & Secrets Management

**File:** `app/config.py`

```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # Salesforce
    sf_instance_url: str
    sf_client_id: str
    sf_client_secret: str
    sf_username: str
    sf_password: str
    sf_api_version: str = "v62.0"
    sf_token_refresh_interval_minutes: int = 110

    # LLM
    gemini_api_key: str
    groq_api_key: str
    gemini_model: str = "gemini-2.0-flash"
    groq_model: str = "llama-3.3-70b-versatile"
    llm_temperature: float = 0.2
    llm_max_tokens: int = 8192

    # Database
    database_url: str           # postgresql+asyncpg://...
    db_pool_min: int = 1
    db_pool_max: int = 5
    db_pool_recycle: int = 300

    # PDF
    pdf_use_playwright: bool = True
    pdf_mermaid_timeout_ms: int = 10000

    class Config:
        env_file = ".env"       # local development only
        case_sensitive = False
```

**Secret Injection (Modal):**

| Modal Secret Name | Environment Variables Contained |
|-------------------|--------------------------------|
| `salesforce-secrets` | `SF_INSTANCE_URL`, `SF_CLIENT_ID`, `SF_CLIENT_SECRET`, `SF_USERNAME`, `SF_PASSWORD` |
| `llm-secrets` | `GEMINI_API_KEY`, `GROQ_API_KEY` |
| `database-secrets` | `DATABASE_URL` |

**Local Development `.env` file** (git-ignored):
```bash
SF_INSTANCE_URL=https://nurontechnologieslimited.my.salesforce.com
SF_CLIENT_ID=...
SF_CLIENT_SECRET=...
SF_USERNAME=...
SF_PASSWORD=...
GEMINI_API_KEY=...
GROQ_API_KEY=...
DATABASE_URL=postgresql+asyncpg://...
```

---

## 11. Error Handling & Resilience

### Error Response Format (RFC 7807 Problem Detail)
```json
{
  "type": "https://flow-documenter.modal.run/errors/salesforce-auth-failure",
  "title": "Salesforce Authentication Failed",
  "status": 401,
  "detail": "OAuth token request returned 401: invalid_client",
  "instance": "/api/v1/flows"
}
```

### Error Taxonomy

| Scenario | HTTP Status | Handling Strategy |
|----------|-------------|-------------------|
| Salesforce auth failure | 503 | Log + return 503 with retry hint |
| Flow not found in Salesforce | 404 | Return descriptive 404 |
| Salesforce API rate limit | 429 | Return 429 with `Retry-After` header |
| Gemini rate limit | — | Silently fallback to Groq |
| Both LLMs unavailable | 503 | Return 503 with retry hint |
| LLM JSON parse failure | 422 | Retry up to 3x with clearer prompt, then 422 |
| Playwright/Chromium crash | — | Fallback to Mermaid code-block in PDF |
| DB connection failure | 503 | Log + return 503 (flow listing still works from SF) |
| DB write failure (download record) | — | Log warning only; PDF still returned to user |
| Request timeout (>300s) | 504 | Modal enforces timeout, returns 504 |

### Retry Strategy
- **Salesforce API:** 3 retries with exponential backoff (1s, 2s, 4s) on 5xx errors
- **LLM API:** No retries on primary (fail-fast to fallback); 2 retries on fallback
- **Database writes:** 2 retries on transient connection errors; write failures are non-fatal for PDF delivery

---

## 12. Security Model

### Authentication & Authorization
- **POC scope:** No user authentication on the API itself (open API protected by obscurity of URL)
- **Future:** Add API key header (`X-API-Key`) or OAuth2 bearer token validation in FastAPI middleware
- **Salesforce credentials:** Never exposed in API responses; stored exclusively in Modal secrets

### Transport Security
- All Modal endpoints are HTTPS by default (TLS 1.3, Modal-managed certificates)
- Neon connections use `sslmode=require` (TLS-encrypted in transit)
- Salesforce API calls via HTTPS only

### Secrets Hygiene
- `.env` file git-ignored (`.gitignore` includes `.env`)
- No credentials in code, logs, or API responses
- Modal secrets encrypted at rest, injected only at container runtime
- Salesforce access token never logged (only `issued_at` metadata)

### Input Validation
- All request parameters validated by Pydantic (type enforcement, max length)
- `flow_api_name` path parameter: regex-validated to `^[a-zA-Z][a-zA-Z0-9_]*$` (prevents path traversal)
- Flow XML from Salesforce treated as untrusted input (XML parsed with `defusedxml` to prevent XXE)

---

## 13. Performance Characteristics

| Operation | Expected Latency | Notes |
|-----------|-----------------|-------|
| Cold start (Modal container) | 10–15s | Includes Chromium init; warm containers reuse existing |
| `GET /flows` | 800ms–1.5s | Salesforce SOQL + DB join |
| `POST /analyze` | 3–8s | Dominanted by LLM API call |
| `POST /download` | 8–20s | LLM + Playwright Mermaid render + WeasyPrint |
| `GET /status` | 100–200ms | Simple DB query |
| Mermaid PNG render | 2–5s | Playwright Chromium headless |
| WeasyPrint PDF render | 1–3s | HTML → PDF conversion |
| Gemini 2.0 Flash (avg) | 2–4s | ~5K tokens I/O |
| Groq Llama 3.3 70B (avg) | 1–2s | Faster inference on LPU hardware |

**Concurrency:** Modal allows `allow_concurrent_inputs=10` per container, meaning 10 simultaneous in-flight requests per container instance. Modal auto-scales containers horizontally.

---

## 14. Project File Structure

```
E:\Salesforce Projects\Scene_CDP_upgrade\
│
├── modal_app.py                    # Modal entry point — image + app definition
├── requirements.txt                # Python dependencies
├── pyproject.toml                  # Project metadata
├── .env.example                    # Template for local dev secrets
├── .env                            # Local secrets (git-ignored)
├── .gitignore
│
└── app/
    ├── main.py                     # FastAPI app instantiation + route registration
    ├── config.py                   # Pydantic Settings — env var management
    │
    ├── api/
    │   ├── __init__.py
    │   ├── routes/
    │   │   ├── __init__.py
    │   │   ├── flows.py            # /flows endpoint handlers
    │   │   └── health.py           # /health endpoint handler
    │   └── models/
    │       ├── __init__.py
    │       ├── requests.py         # Pydantic request models
    │       └── responses.py        # Pydantic response models
    │
    ├── salesforce/
    │   ├── __init__.py
    │   └── client.py               # SalesforceClient — Tooling API wrapper
    │
    ├── ai/
    │   ├── __init__.py
    │   ├── analyzer.py             # FlowAnalyzer — LLM orchestration + fallback
    │   └── prompts.py              # System + user prompt templates
    │
    ├── pdf/
    │   ├── __init__.py
    │   ├── generator.py            # PDFGenerator — full pipeline
    │   ├── mermaid.py              # Playwright Mermaid → PNG renderer
    │   └── templates/
    │       ├── document.html       # HTML template for PDF
    │       └── styles.css          # CSS for PDF styling
    │
    ├── db/
    │   ├── __init__.py
    │   ├── database.py             # SQLAlchemy async engine + session factory
    │   ├── models.py               # SQLAlchemy ORM table models
    │   ├── repository.py           # FlowRepository — all DB queries
    │   └── schema.sql              # Raw SQL schema (for Neon init)
    │
    └── core/
        ├── __init__.py
        ├── exceptions.py           # Custom exception classes
        ├── logging.py              # Structured JSON logging setup
        └── middleware.py           # Request logger, error handler middleware
```

---

## 15. Deployment Topology

```
┌──────────────────────────────────────────────────────────────────────┐
│                         MODAL.COM PLATFORM                            │
│                                                                        │
│  ┌──────────────────────────────────────────────────────────────┐    │
│  │  App: "sf-flow-documenter"                                    │    │
│  │                                                               │    │
│  │  Function: fastapi_app (ASGI)                                 │    │
│  │  ┌─────────────────────────────────────────────────────┐     │    │
│  │  │  Container Image (Debian Slim + Python 3.12)         │     │    │
│  │  │  ├── FastAPI + Uvicorn                               │     │    │
│  │  │  ├── WeasyPrint + dependencies (Cairo, Pango)        │     │    │
│  │  │  ├── Playwright + Chromium (~130MB)                  │     │    │
│  │  │  ├── google-generativeai SDK                         │     │    │
│  │  │  ├── openai SDK (for Groq)                           │     │    │
│  │  │  ├── asyncpg + SQLAlchemy                            │     │    │
│  │  │  └── httpx, markdown, Pygments                       │     │    │
│  │  └─────────────────────────────────────────────────────┘     │    │
│  │                                                               │    │
│  │  Secrets (encrypted at rest):                                 │    │
│  │  ├── salesforce-secrets                                       │    │
│  │  ├── llm-secrets                                              │    │
│  │  └── database-secrets                                         │    │
│  │                                                               │    │
│  │  Public URL:                                                   │    │
│  │  https://{user}--sf-flow-documenter-fastapi-app.modal.run     │    │
│  └──────────────────────────────────────────────────────────────┘    │
│                                                                        │
│  Scaling Policy:                                                       │
│  ├── min_containers = 0  (scale to zero, free tier friendly)          │
│  ├── allow_concurrent_inputs = 10                                      │
│  └── Auto-scales up on traffic spike                                   │
└──────────────────────────────────────────────────────────────────────┘

        │                          │                       │
        ▼                          ▼                       ▼
┌───────────────┐      ┌──────────────────────┐  ┌────────────────────┐
│  SALESFORCE   │      │   GOOGLE AI STUDIO   │  │  NEON TECH         │
│               │      │                      │  │                    │
│  Tooling API  │      │  Gemini 2.0 Flash    │  │  Serverless        │
│  v62.0        │      │  (free tier)         │  │  PostgreSQL        │
│               │      │                      │  │  Region: US-East   │
│  nurontech.   │      │  Fallback:           │  │                    │
│  my.salesfor  │      │  Groq Llama 3.3      │  │  DB: flow_doc      │
│  ce.com       │      │  70B                 │  │  Branch: main      │
└───────────────┘      └──────────────────────┘  └────────────────────┘
```

---

## 16. Scalability & Future Considerations

### Current POC Limitations
- **Authentication:** No per-user auth on the API (open endpoint)
- **Flow size:** Very large flows (>500KB XML) may hit LLM context limits
- **Concurrency:** Playwright is memory-intensive; high concurrency may require more containers
- **Caching:** No caching of analysis results — same flow re-analyzed on every request

### Recommended Next Steps (Post-POC)
| Enhancement | Priority | Effort |
|-------------|----------|--------|
| Add API key authentication (`X-API-Key` header) | High | Low |
| Cache LLM analysis results in DB (avoid re-analysis) | High | Medium |
| Background job queue (Modal `@app.function` as job worker) for large flows | Medium | Medium |
| Store generated PDFs in object storage (S3/R2) for re-download | Medium | Medium |
| Webhook: notify a URL when analysis completes (async pattern) | Medium | Low |
| Second feature: [Future expansion as discussed] | High | TBD |
| Multi-org support (multiple Salesforce orgs per deployment) | Low | High |
| Rate limiting per client IP (`slowapi` + Redis) | Medium | Low |
| Alembic migrations for schema management | Medium | Low |
