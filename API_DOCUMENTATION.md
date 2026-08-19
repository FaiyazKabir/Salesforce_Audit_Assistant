# Salesforce Audit & Flow Documenter API - Frontend Integration Guide

> **API Version**: `1.0.0-POC`  
> **Base URL (Production)**: `https://faiyazkabir50--sf-flow-documenter-fastapi-app.modal.run/api/v1`  
> **Base URL (Local)**: `http://localhost:8000/api/v1`  
> **Swagger UI Docs**: `/docs` | **ReDoc**: `/redoc`

---

## 📋 Table of Contents

1. [Architecture & Overview](#1-architecture--overview)
2. [Authentication & Authorization](#2-authentication--authorization)
3. [Global Response Headers & Error Handling](#3-global-response-headers--error-handling)
4. [TypeScript Data Interfaces](#4-typescript-data-interfaces)
5. [API Endpoint Reference](#5-api-endpoint-reference)
   - [System & Health Endpoints](#51-system--health-endpoints)
   - [Authentication & OAuth Endpoints](#52-authentication--oauth-endpoints)
   - [Salesforce Flow Documentation Endpoints](#53-salesforce-flow-documentation-endpoints)
   - [Data Cloud Segment Audit Endpoints](#54-data-cloud-segment-audit-endpoints)
6. [Frontend Client Code Examples](#6-frontend-client-code-examples)

---

## 1. Architecture & Overview

The Salesforce Audit & Flow Documenter API provides serverless backend capabilities for:
1. **Salesforce Flow Documentation**: Fetching metadata XML, performing 2-pass LLM analysis (Gemini/Groq), rendering Mermaid flow diagrams, and generating print-ready PDF/Markdown documentation.
2. **Data Cloud Segment Auditing**: Synthesizing 4-stage audit reports across Calculated Insights (CI), Data Model Objects (DMO/DLO), and Identity Resolution (IR), with automatic PDF generation and Cloudflare R2 backup.
3. **Multi-Tenant Credentials**: Secure AES-128 credential encryption, automated token refresh, and OAuth 2.0 with PKCE.

---

## 2. Authentication & Authorization

### 🔑 Authentication Methods

1. **Bearer Token Authentication (JWT)**:
   - Required for all protected routes (`/auth/me`, `/auth/salesforce`, `/flows/*`, `/segments/*`).
   - Header Format:
     ```http
     Authorization: Bearer <your_jwt_access_token>
     ```
   - Tokens expire after 24 hours (1440 minutes). Obtain tokens via `/auth/login` or `/auth/token`.

2. **Optional Salesforce Org Bearer Token Override (`X-Salesforce-Token`)**:
   - For `/flows/*` and `/segments/*` routes, clients can dynamically pass a direct Salesforce session/bearer token via custom header to override the database-stored Salesforce credentials:
     ```http
     X-Salesforce-Token: <salesforce_access_token>
     ```

3. **OAuth 2.0 PKCE Flow (Salesforce Integration)**:
   - Step 1: Frontend calls `GET /api/v1/auth/oauth/login/salesforce` to retrieve `authorization_url`, `code_verifier`, and `redirect_uri`.
   - Step 2: Store `code_verifier` in browser storage (`sessionStorage`/`localStorage`).
   - Step 3: Redirect user browser to `authorization_url`.
   - Step 4: Salesforce redirects back to callback URL or frontend callback handler with `code`.
   - Step 5: Frontend posts `{ provider: "salesforce", code, redirect_uri, code_verifier }` to `POST /api/v1/auth/oauth/callback` to complete token exchange.

---

## 3. Global Response Headers & Error Handling

### ⏱️ Custom Response Headers

Every API response includes execution timing metadata:
- `X-Process-Time-Ms`: Server-side processing time in milliseconds (e.g. `45.21`).

File download endpoints (`/flows/{api_name}/download`, `/segments/{api_name}/download`) return additional headers:
- `Content-Disposition`: e.g. `attachment; filename="MyFlow_documentation.pdf"`
- `X-Flow-Api-Name`: Salesforce API name of the target resource.
- `X-Model-Used`: Model used for analysis (e.g. `gemini-2.0-flash` or `cached-file-store`).
- `X-Processing-Time-Ms`: Time spent during AI analysis/rendering.
- `X-Download-Count`: Incremental count of total downloads for this item.

---

### ⚠️ Standard Error Response Format (RFC 7807)

All non-2xx response status codes return a JSON object adhering to RFC 7807 Problem Details:

```json
{
  "type": "https://flow-documenter.modal.run/errors/auth-failed",
  "title": "Authentication Failed",
  "status": 401,
  "detail": "Invalid or expired authentication token",
  "instance": "/api/v1/flows/Account_Update_Flow/analyze"
}
```

#### Error Code Reference:
| HTTP Status | Error Title | Description / Trigger |
| :--- | :--- | :--- |
| `401 Unauthorized` | Authentication Failed | Missing, malformed, or expired JWT bearer token. |
| `403 Forbidden` | Signup Disabled | Public registration attempts (`/auth/register` or `/auth/signup`). |
| `404 Not Found` | Flow / Report Not Found | Requested Flow or Segment report does not exist. |
| `422 Unprocessable` | Flow Analysis Failure | Invalid XML payload or LLM parsing error during analysis. |
| `503 Service Unavailable` | Salesforce Auth / LLM Unavailable | Salesforce session expired or LLM rate limits exceeded. |
| `500 Internal Error` | Internal Server Error | Unexpected system error. |

---

## 4. TypeScript Data Interfaces

Copy and paste these TypeScript interface definitions into your frontend project (e.g., `src/types/api.ts`):

```typescript
// Authentication & User Models
export interface LoginRequest {
  username: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string; // "bearer"
  expires_in_minutes: int;
}

export interface UserResponse {
  id: number;
  username: string;
  email?: string | null;
  full_name?: string | null;
  role: string; // e.g. "super admin"
  isactive: string; // e.g. "admin"
  oauth_provider?: string | null;
  created_at: string; // ISO 8601
}

export interface OAuthCallbackRequest {
  provider: string; // "salesforce" | "google"
  code: string;
  redirect_uri?: string | null;
  code_verifier?: string | null;
}

export interface OAuthLoginResponse {
  provider: string;
  authorization_url: string;
  code_verifier?: string;
  redirect_uri?: string;
}

export interface SalesforceConnectRequest {
  instance_url: string; // e.g. "https://mycompany.my.salesforce.com"
  client_id?: string | null;
  client_secret?: string | null;
  refresh_token?: string | null;
  access_token?: string | null;
}

// Health Model
export interface HealthResponse {
  status: "healthy" | "degraded";
  salesforce_connected: boolean;
  database_connected: boolean;
  timestamp: string;
}

// Flow Models
export interface FlowItem {
  flow_id: string;
  api_name: string;
  label: string;
  process_type: string;
  status: string; // "Active" | "Draft" | "Obsolete"
  downloaded: boolean;
  is_analyzed: boolean;
  org_url?: string | null;
  download_count: number;
  last_downloaded_at?: string | null;
}

export interface FlowListResponse {
  total: number;
  flows: FlowItem[];
}

export interface FlowAnalysisResponse {
  flow_api_name: string;
  summary_markdown: string;
  mermaid_diagram: string;
  mermaid_code?: string | null;
  key_steps: string[];
  org_url?: string | null;
  is_cached: boolean;
  storage_path?: string | null;
  model_used: string;
  tokens_used: number;
  processing_time_ms: number;
}

export interface FlowStatusResponse {
  flow_api_name: string;
  downloaded: boolean;
  is_analyzed: boolean;
  org_url?: string | null;
  storage_path?: string | null;
  download_count: number;
  first_downloaded_at?: string | null;
  last_downloaded_at?: string | null;
  file_url?: string;
}

// Data Cloud Segment Models
export interface SegmentItem {
  segment_id?: string | null;
  api_name: string;
  label: string;
  target_dmo: string; // e.g. "UnifiedIndividual__dlm"
  total_member_count: number;
  status: string;
  downloaded: boolean;
  is_analyzed: boolean;
  org_url?: string | null;
  download_count: number;
  last_downloaded_at?: string | null;
}

export interface SegmentListResponse {
  total: number;
  segments: SegmentItem[];
}

export interface SegmentAnalysisResponse {
  segment_api_name: string;
  segment_label: string;
  target_dmo: string;
  org_url?: string | null;
  summary_markdown: string;
  mermaid_diagram: string;
  mermaid_code?: string | null;
  key_insights: string[];
  sample_rows: Record<string, any>[];
  is_cached: boolean;
  storage_path?: string | null;
  ci_file_path?: string | null;
  dmo_file_path?: string | null;
  ir_file_path?: string | null;
}

export interface SegmentStatusResponse {
  segment_api_name: string;
  downloaded: boolean;
  is_analyzed: boolean;
  org_url?: string | null;
  storage_path?: string | null;
  download_count: number;
  first_downloaded_at?: string | null;
  last_downloaded_at?: string | null;
}

export interface SubReportResponse {
  segment_api_name: string;
  report_type: "ci" | "dmo" | "ir";
  content: string; // Raw Markdown string
}

// Problem Details Error Model
export interface ApiErrorResponse {
  type: string;
  title: string;
  status: number;
  detail: string;
  instance: string;
}
```

---

## 5. API Endpoint Reference

### 5.1 System & Health Endpoints

#### `GET /`
- **Description**: Public service info and status ping.
- **Authentication**: None required.
- **Response `200 OK`**:
  ```json
  {
    "service": "Salesforce Flow Documenter API",
    "version": "1.0.0-POC",
    "status": "running",
    "docs": "/docs"
  }
  ```

---

#### `GET /api/v1/health`
- **Description**: Evaluates database (Neon Postgres) and Salesforce API connectivity status.
- **Authentication**: None required.
- **Response `200 OK`**:
  ```json
  {
    "status": "healthy",
    "salesforce_connected": true,
    "database_connected": true,
    "timestamp": "2026-08-06T18:56:00.000Z"
  }
  ```

---

### 5.2 Authentication & OAuth Endpoints

#### `POST /api/v1/auth/login`
- **Description**: Authenticate with JSON payload and receive JWT Bearer Token.
- **Authentication**: None required.
- **Request Body**:
  ```json
  {
    "username": "Faiyaz",
    "password": "YourPasswordHere"
  }
  ```
- **Response `200 OK`**:
  ```json
  {
    "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
    "token_type": "bearer",
    "expires_in_minutes": 1440
  }
  ```

---

#### `POST /api/v1/auth/token`
- **Description**: Standard OAuth2 Password Bearer login for form-data client compatibility.
- **Authentication**: None required.
- **Content-Type**: `application/x-www-form-urlencoded`
- **Form Fields**: `username=Faiyaz`, `password=YourPasswordHere`
- **Response `200 OK`**: Matches `POST /auth/login`.

---

#### `GET /api/v1/auth/me`
- **Description**: Retrieves current authenticated user profile.
- **Authentication**: Bearer Token required (`Authorization: Bearer <token>`).
- **Response `200 OK`**:
  ```json
  {
    "id": 1,
    "username": "Faiyaz",
    "email": "faiyaz@admin.local",
    "full_name": null,
    "role": "super admin",
    "isactive": "admin",
    "oauth_provider": null,
    "created_at": "2026-08-05T22:00:00.000Z"
  }
  ```

---

#### `GET /api/v1/auth/oauth/login/{provider}`
- **Description**: Returns OAuth Authorization URL for social login / Salesforce connection.
- **Path Parameters**:
  - `provider`: `salesforce` or `google`
- **Authentication**: None required.
- **Response `200 OK` (Salesforce Example)**:
  ```json
  {
    "provider": "salesforce",
    "authorization_url": "https://nurontechnologieslimited.my.salesforce.com/services/oauth2/authorize?response_type=code&client_id=...&redirect_uri=...&code_challenge=...&code_challenge_method=S256&state=...",
    "code_verifier": "abcdef123456...",
    "redirect_uri": "https://faiyazkabir50--sf-flow-documenter-fastapi-app.modal.run/api/v1/auth/oauth/callback"
  }
  ```

---

#### `POST /api/v1/auth/oauth/callback`
- **Description**: Programmatic code exchange endpoint for OAuth authorization code.
- **Authentication**: None required.
- **Request Body**:
  ```json
  {
    "provider": "salesforce",
    "code": "aPrx18...",
    "redirect_uri": "https://faiyazkabir50--sf-flow-documenter-fastapi-app.modal.run/api/v1/auth/oauth/callback",
    "code_verifier": "abcdef123456..."
  }
  ```
- **Response `200 OK`**: Returns `TokenResponse`.

---

#### `POST /api/v1/auth/salesforce`
- **Description**: Connect and save encrypted Salesforce Org credentials / Bearer access tokens directly to database.
- **Authentication**: Bearer Token required.
- **Request Body**:
  ```json
  {
    "instance_url": "https://nurontechnologieslimited.my.salesforce.com",
    "client_id": "3MVG9...",
    "client_secret": "123456789...",
    "refresh_token": "5Aep86...",
    "access_token": "00D..."
  }
  ```
- **Response `200 OK`**:
  ```json
  {
    "status": "connected",
    "message": "Salesforce Org 'https://nurontechnologieslimited.my.salesforce.com' successfully authenticated and saved.",
    "user": "Faiyaz",
    "instance_url": "https://nurontechnologieslimited.my.salesforce.com"
  }
  ```

---

### 5.3 Salesforce Flow Documentation Endpoints

#### `GET /api/v1/flows`
- **Description**: Fetches all Salesforce flows from the connected org merged with analysis/download statistics.
- **Authentication**: Bearer Token required.
- **Headers (Optional)**: `X-Salesforce-Token`
- **Query Parameters**:
  - `status` (string, optional, default: `"all"`): Filter flows by status (`"active"`, `"inactive"`, or `"all"`).
- **Response `200 OK`**:
  ```json
  {
    "total": 2,
    "flows": [
      {
        "flow_id": "3018c000000Xyz123",
        "api_name": "Account_Update_Automation",
        "label": "Account Update Automation",
        "process_type": "AutoLaunchedFlow",
        "status": "Active",
        "downloaded": true,
        "is_analyzed": true,
        "org_url": "https://nurontechnologieslimited.my.salesforce.com",
        "download_count": 4,
        "last_downloaded_at": "2026-08-06T14:20:00.000Z"
      }
    ]
  }
  ```

---

#### `POST /api/v1/flows/{flow_api_name}/analyze`
- **Description**: Triggers 2-Pass Agentic AI analysis on specified Salesforce Flow XML. Uses cached storage if present.
- **Authentication**: Bearer Token required.
- **Headers (Optional)**: `X-Salesforce-Token`
- **Path Parameters**:
  - `flow_api_name`: API name of the flow (e.g. `Account_Update_Automation`).
- **Response `200 OK`**:
  ```json
  {
    "flow_api_name": "Account_Update_Automation",
    "summary_markdown": "# Account Update Automation Flow Summary\n...",
    "mermaid_diagram": "graph TD;\nA[Start] --> B[Decision: Is Account Active?];",
    "mermaid_code": "graph TD;\nA[Start] --> B[Decision: Is Account Active?];",
    "key_steps": [
      "Triggers on Account Update",
      "Validates Active Status",
      "Updates Sub-Records"
    ],
    "org_url": "https://nurontechnologieslimited.my.salesforce.com",
    "is_cached": false,
    "storage_path": "storage/flows/Account_Update_Automation.md",
    "model_used": "gemini-2.0-flash",
    "tokens_used": 1420,
    "processing_time_ms": 3200
  }
  ```

---

#### `POST /api/v1/flows/{flow_api_name}/download`
- **Description**: Generates and streams print-ready styled PDF documentation for the specified flow.
- **Authentication**: Bearer Token required.
- **Headers (Optional)**: `X-Salesforce-Token`
- **Path Parameters**:
  - `flow_api_name`: API name of the flow.
- **Response `200 OK`**:
  - **Content-Type**: `application/pdf`
  - **Body**: Binary PDF Stream.
  - **Headers**:
    ```http
    Content-Disposition: attachment; filename="Account_Update_Automation_documentation.pdf"
    X-Flow-Api-Name: Account_Update_Automation
    X-Model-Used: gemini-2.0-flash
    X-Processing-Time-Ms: 2850
    X-Download-Count: 5
    ```

---

#### `GET /api/v1/flows/{flow_api_name}/markdown`
- **Description**: Retrieves raw `.md` Markdown documentation file content.
- **Authentication**: Bearer Token required.
- **Path Parameters**: `flow_api_name`
- **Response `200 OK`**:
  - **Content-Type**: `text/markdown`
  - **Body**: Plaintext Markdown.

---

#### `GET /api/v1/flows/{flow_api_name}/status`
- **Description**: Returns download count, timestamps, and analysis cache status for specified flow.
- **Authentication**: Bearer Token required.
- **Path Parameters**: `flow_api_name`
- **Response `200 OK`**:
  ```json
  {
    "flow_api_name": "Account_Update_Automation",
    "downloaded": true,
    "is_analyzed": true,
    "org_url": "https://nurontechnologieslimited.my.salesforce.com",
    "storage_path": "storage/flows/Account_Update_Automation.md",
    "download_count": 5,
    "first_downloaded_at": "2026-08-06T10:00:00.000Z",
    "last_downloaded_at": "2026-08-06T15:00:00.000Z",
    "file_url": "/api/v1/flows/Account_Update_Automation/markdown"
  }
  ```

---

### 5.4 Data Cloud Segment Audit Endpoints

#### `GET /api/v1/segments`
- **Description**: List all Salesforce Data Cloud segments with audit metrics.
- **Authentication**: Bearer Token required.
- **Headers (Optional)**: `X-Salesforce-Token`
- **Query Parameters**:
  - `status` (string, default: `"all"`): Filter by status (`"active"`, `"inactive"`, or `"all"`).
- **Response `200 OK`**:
  ```json
  {
    "total": 1,
    "segments": [
      {
        "segment_id": "00D8c000000Seg1",
        "api_name": "High_Value_Churn_Risk_Segment",
        "label": "High Value Churn Risk Customers",
        "target_dmo": "UnifiedIndividual__dlm",
        "total_member_count": 48200,
        "status": "Active",
        "downloaded": true,
        "is_analyzed": true,
        "org_url": "https://nurontechnologieslimited.my.salesforce.com",
        "download_count": 2,
        "last_downloaded_at": "2026-08-06T16:00:00.000Z"
      }
    ]
  }
  ```

---

#### `POST /api/v1/segments/{segment_api_name}/analyze`
- **Description**: Triggers the 4-stage Data Cloud Audit pipeline: parallel CI, DMO/DLO, and Identity Resolution (IR) sub-report analysis + Master Report synthesis.
- **Authentication**: Bearer Token required.
- **Headers (Optional)**: `X-Salesforce-Token`
- **Path Parameters**: `segment_api_name`
- **Response `200 OK`**:
  ```json
  {
    "segment_api_name": "High_Value_Churn_Risk_Segment",
    "segment_label": "High Value Churn Risk Customers",
    "target_dmo": "UnifiedIndividual__dlm",
    "org_url": "https://nurontechnologieslimited.my.salesforce.com",
    "summary_markdown": "# High Value Churn Risk Segment Audit Report\n...",
    "mermaid_diagram": "graph TD;\nCI[Calculated Insights] --> DMO[UnifiedIndividual__dlm];",
    "mermaid_code": "graph TD;\nCI[Calculated Insights] --> DMO[UnifiedIndividual__dlm];",
    "key_insights": [
      "Segment uses 3 Calculated Insights rules",
      "Linked to Unified Individual DMO",
      "Identity Resolution match rate: 94.2%"
    ],
    "sample_rows": [],
    "is_cached": false,
    "storage_path": "storage/segments/High_Value_Churn_Risk_Segment/master.md",
    "ci_file_path": "storage/segments/High_Value_Churn_Risk_Segment/ci.md",
    "dmo_file_path": "storage/segments/High_Value_Churn_Risk_Segment/dmo.md",
    "ir_file_path": "storage/segments/High_Value_Churn_Risk_Segment/ir.md"
  }
  ```

---

#### `GET /api/v1/segments/{segment_api_name}`
- **Description**: Returns audit status and download metrics for specified Data Cloud segment.
- **Authentication**: Bearer Token required.
- **Path Parameters**: `segment_api_name`
- **Response `200 OK`**: Returns `SegmentStatusResponse`.

---

#### `GET /api/v1/segments/{segment_api_name}/sub-reports/{report_type}`
- **Description**: Fetches individual sub-report raw Markdown text.
- **Authentication**: Bearer Token required.
- **Path Parameters**:
  - `segment_api_name`: API name of segment.
  - `report_type`: `ci` (Calculated Insights), `dmo` (Data Model Objects), or `ir` (Identity Resolution).
- **Response `200 OK`**:
  ```json
  {
    "segment_api_name": "High_Value_Churn_Risk_Segment",
    "report_type": "ci",
    "content": "# Calculated Insights Sub-Report\n..."
  }
  ```

---

#### `GET /api/v1/segments/{segment_api_name}/download`
- **Description**: Downloads Master Segment Audit Report as PDF or Markdown. Automatically uploads PDF to Cloudflare R2 bucket.
- **Authentication**: Bearer Token required.
- **Query Parameters**:
  - `format` (string, optional, default: `"pdf"`): Format option: `"pdf"` or `"markdown"` / `"md"`.
- **Response `200 OK`**:
  - **Content-Type**: `application/pdf` (when format=`pdf`) or `text/markdown` (when format=`markdown`).
  - **Body**: Binary PDF or Markdown stream.

---

## 6. Frontend Client Code Examples

### 🔹 Axios API Client Setup (`src/api/client.ts`)

```typescript
import axios from "axios";

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "https://faiyazkabir50--sf-flow-documenter-fastapi-app.modal.run/api/v1";

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    "Content-Type": "application/json",
  },
});

// Interceptor to inject JWT Bearer Token
apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem("access_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});
```

---

### 🔹 User Login Example

```typescript
import { apiClient } from "./client";
import { TokenResponse, UserResponse } from "../types/api";

export async function loginUser(username: string, password: string): Promise<TokenResponse> {
  const response = await apiClient.post<TokenResponse>("/auth/login", {
    username,
    password,
  });
  
  // Save JWT Token
  localStorage.setItem("access_token", response.data.access_token);
  return response.data;
}

export async function fetchCurrentUser(): Promise<UserResponse> {
  const response = await apiClient.get<UserResponse>("/auth/me");
  return response.data;
}
```

---

### 🔹 Flow List & Trigger AI Analysis

```typescript
import { apiClient } from "./client";
import { FlowListResponse, FlowAnalysisResponse } from "../types/api";

export async function getFlows(status: "all" | "active" | "inactive" = "all"): Promise<FlowListResponse> {
  const response = await apiClient.get<FlowListResponse>("/flows", {
    params: { status },
  });
  return response.data;
}

export async function analyzeFlow(flowApiName: string): Promise<FlowAnalysisResponse> {
  const response = await apiClient.post<FlowAnalysisResponse>(`/flows/${flowApiName}/analyze`);
  return response.data;
}
```

---

### 🔹 PDF Download Handler (Browser Triggered Blob Download)

```typescript
import { API_BASE_URL } from "./client";

export async function downloadFlowPdf(flowApiName: string): Promise<void> {
  const token = localStorage.getItem("access_token");
  
  const response = await fetch(`${API_BASE_URL}/flows/${flowApiName}/download`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
    },
  });

  if (!response.ok) {
    throw new Error(`Failed to download PDF: ${response.statusText}`);
  }

  // Convert response to Blob
  const blob = await response.blob();
  const url = window.URL.createObjectURL(blob);
  
  // Trigger file download in browser
  const link = document.createElement("a");
  link.href = url;
  link.download = `${flowApiName}_documentation.pdf`;
  document.body.appendChild(link);
  link.click();
  
  // Clean up URL object
  link.remove();
  window.URL.revokeObjectURL(url);
}
```

---

### 🔹 Salesforce OAuth PKCE Integration Flow

```typescript
import { apiClient } from "./client";
import { OAuthLoginResponse, TokenResponse } from "../types/api";

// 1. Initiate OAuth Flow
export async function startSalesforceOAuth(): Promise<void> {
  const response = await apiClient.get<OAuthLoginResponse>("/auth/oauth/login/salesforce");
  const { authorization_url, code_verifier, redirect_uri } = response.data;
  
  // Store code_verifier & redirect_uri for callback step
  if (code_verifier) {
    sessionStorage.setItem("sf_code_verifier", code_verifier);
  }
  if (redirect_uri) {
    sessionStorage.setItem("sf_redirect_uri", redirect_uri);
  }

  // Redirect user to Salesforce login
  window.location.href = authorization_url;
}

// 2. Handle OAuth Redirect Callback
export async function handleOAuthCallback(code: string): Promise<TokenResponse> {
  const code_verifier = sessionStorage.getItem("sf_code_verifier");
  const redirect_uri = sessionStorage.getItem("sf_redirect_uri");

  const response = await apiClient.post<TokenResponse>("/auth/oauth/callback", {
    provider: "salesforce",
    code,
    redirect_uri,
    code_verifier,
  });

  // Save new session token
  localStorage.setItem("access_token", response.data.access_token);
  return response.data;
}
```

---

### 🔹 Data Cloud Segment Audit & PDF Download

```typescript
import { apiClient } from "./client";
import { SegmentListResponse, SegmentAnalysisResponse, SubReportResponse } from "../types/api";

export async function getSegments(): Promise<SegmentListResponse> {
  const response = await apiClient.get<SegmentListResponse>("/segments");
  return response.data;
}

export async function analyzeSegment(segmentApiName: string): Promise<SegmentAnalysisResponse> {
  const response = await apiClient.post<SegmentAnalysisResponse>(`/segments/${segmentApiName}/analyze`);
  return response.data;
}

export async function fetchSubReport(segmentApiName: string, reportType: "ci" | "dmo" | "ir"): Promise<SubReportResponse> {
  const response = await apiClient.get<SubReportResponse>(`/segments/${segmentApiName}/sub-reports/${reportType}`);
  return response.data;
}
```
