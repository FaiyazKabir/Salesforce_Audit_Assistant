import re
import json
import time
from typing import Dict, Any, Optional
from app.config import settings
from app.core.logging import logger
from app.ai.prompts import (
    SYSTEM_PROMPT,
    USER_PROMPT_TEMPLATE,
    PASS1_DETAILS_SYSTEM_PROMPT,
    PASS1_USER_PROMPT_TEMPLATE,
    PASS2_MERMAID_SYSTEM_PROMPT,
    PASS2_USER_PROMPT_TEMPLATE
)

# Fallback structured response for mock / offline testing
MOCK_ANALYSIS_RESPONSE = {
    "summary_markdown": """## 1. Executive Summary & Objective
This audit report provides a technical and control evaluation of the **Account Onboarding Flow** (`Account_Onboarding_Flow`). The primary business objective of this automated record-triggered process is to classify newly created or modified Salesforce Account records and dynamically determine account tier priority for customer success assignment.

## 2. Process Trigger & Entry Scope
- **Triggering Event**: Record Creation or Record Field Modification (Record-Triggered Flow).
- **Target SObject**: `Account`
- **Execution Context**: Runs after save (`ActionsAndRelatedRecords` context).
- **Filter Criteria**: Evaluates upon change of the `Type` field value.

## 3. Detailed Step-by-Step Flow Logic Narrative
1. **Trigger & Initialization**: The process initiates automatically whenever an `Account` record is created or updated in Salesforce. The system captures `$Record` fields including `Account.Id`, `Account.Type`, and `Account.Name`.
2. **Decision Node — `Check Account Type`**:
   - The flow evaluates the `$Record.Type` field against predefined organizational rules.
   - **Path A — Enterprise Tier (`Type == 'Enterprise'`)**: If true, execution routes to the High-Priority Assignment node.
   - **Path B — Standard Tier (`Default Outcome`)**: If false or missing, execution routes to the Normal-Priority Assignment node.
3. **Variable & Field Assignments**:
   - **High-Priority Node**: Assigns `$Record.Priority__c = 'High'` and sets `$Record.Customer_Segment__c = 'Strategic'`.
   - **Normal-Priority Node**: Assigns `$Record.Priority__c = 'Normal'` and sets `$Record.Customer_Segment__c = 'Standard'`.
4. **Data Operations & Persistence**: The updated fields are saved to the target SObject in a single consolidated DML transaction, minimizing database overhead and adhering to Salesforce bulkification standards.

## 4. Data Operations & System Interactions
- **SOQL / Get Records**: None required (uses implicit `$Record` context).
- **DML Operations**: 1 record update operation executed within standard context.
- **External Interfaces / Apex Invocations**: No callouts or external service integrations detected.

## 5. Audit Risk & Control Evaluation
- **Bulkification Status**: **COMPLIANT** — Executes within record-triggered framework without governor limit risks.
- **Error / Fault Handling**: **LOW RISK** — Simple field assignment without complex SOQL query vulnerabilities.
- **Governance Recommendation**: Consider adding an explicit fault connector to log potential assignment errors to an Audit Log object for compliance tracking.
""",
    "mermaid_diagram": """flowchart TD
    Start([Record Trigger: Account Created / Updated]) --> CheckType{Decision: Account Type == 'Enterprise'?}
    CheckType -->|Yes: Enterprise| AssignVIP[Assignment: Priority = High\nSegment = Strategic]
    CheckType -->|No: Standard / Default| AssignStd[Assignment: Priority = Normal\nSegment = Standard]
    AssignVIP --> Commit[DML Commit: Update Account Record]
    AssignStd --> Commit
    Commit --> End([End Flow Execution])
""",
    "key_steps": [
        "Record-Triggered Execution initiated on Account SObject save",
        "Context variables loaded ($Record.Type, $Record.Id)",
        "Decision Evaluation: Check Account Type for Enterprise classification",
        "Branch Execution: Assign Priority = 'High' for Enterprise accounts",
        "Branch Execution: Assign Priority = 'Normal' for standard accounts",
        "DML Transaction: Commit field updates to Salesforce SObject",
        "Process Completed with full audit trace"
    ]
}




def extract_json_from_response(text: str) -> dict[str, Any]:
    """Parse JSON from LLM response string with markdown fence cleanup."""
    text = text.strip()
    # Try direct parse
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Extract ```json ... ``` block
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    # Extract first { ... } block
    match = re.search(r"(\{.*\})", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    raise ValueError("Failed to extract valid JSON from LLM response text")


from app.ai.validate_mermaid import validate_mermaid_with_cli


def validate_mermaid_syntax(mermaid_code: str) -> tuple[bool, Optional[str]]:
    """
    Validates Mermaid diagram syntax.
    Returns (is_valid, error_message).
    """
    if not mermaid_code or not isinstance(mermaid_code, str):
        return False, "Mermaid diagram code is empty."
    code = mermaid_code.strip()
    if not (code.startswith("flowchart") or code.startswith("graph") or code.startswith("sequenceDiagram")):
        return False, "Mermaid code must start with 'flowchart', 'graph', or 'sequenceDiagram'."
    if "-->" not in code and "---" not in code and "->" not in code:
        return False, "Mermaid diagram must contain valid connection arrows (e.g. -->)."
    if code.count("[") != code.count("]") or code.count("{") != code.count("}"):
        return False, "Mermaid code contains unbalanced node brackets '[' or '{'."
    return True, None


def sanitize_mermaid_code(mermaid_code: str) -> str:
    """Fallback sanitizer to fix common syntax issues."""
    if not mermaid_code:
        return "flowchart TD\n    Start([Start Flow]) --> End([End Flow])"
    code = mermaid_code.strip()
    if not (code.startswith("flowchart") or code.startswith("graph")):
        code = "flowchart TD\n" + code
    # Clean invalid characters in node text
    code = re.sub(r'\(+(?![^\"]*\"[^\"]*\")(?=[^\)]*\()', '', code)
    return code


def _normalize_analysis_response(result: dict[str, Any]) -> dict[str, Any]:
    """Ensures response dictionary strictly contains summary_markdown, mermaid_diagram, and mermaid_code keys."""
    summary = result.get("summary_markdown") or result.get("summary") or ""
    mermaid = result.get("mermaid_diagram") or result.get("mermaid_code") or result.get("mermaid") or ""
    key_steps = result.get("key_steps") or []

    result["summary_markdown"] = summary
    result["mermaid_diagram"] = mermaid
    result["mermaid_code"] = mermaid
    result["key_steps"] = key_steps
    return result


class FlowAnalyzer:
    """
    LLM Flow Analyzer featuring 2-Pass Agentic Looping with Mermaid CLI Validation & Exit Clauses,
    with primary (Gemini 2.0 Flash) -> fallback (Groq Llama 3.3 70B) -> mock offline execution.
    """

    async def analyze(
        self,
        flow_api_name: str,
        flow_label: str,
        process_type: str,
        flow_xml: str
    ) -> dict[str, Any]:
        start_time = time.perf_counter()

        # 1. Try Gemini 2.0 Flash 2-Pass Agentic Looping
        if settings.gemini_api_key:
            try:
                logger.info(f"Analyzing flow '{flow_api_name}' via 2-Pass Agentic Looping ({settings.gemini_model})...")
                result = await self._analyze_with_gemini_2pass(flow_api_name, flow_label, process_type, flow_xml)
                elapsed_ms = int((time.perf_counter() - start_time) * 1000)
                result.update({
                    "flow_api_name": flow_api_name,
                    "model_used": settings.gemini_model,
                    "processing_time_ms": elapsed_ms
                })
                return _normalize_analysis_response(result)
            except Exception as e:
                logger.warning(f"Primary LLM (Gemini 2-Pass) failed: {e}. Attempting Groq fallback...")

        # 2. Try Groq Llama 3.3 70B Fallback
        if settings.groq_api_key:
            try:
                logger.info(f"Analyzing flow '{flow_api_name}' via Groq Agentic Looping ({settings.groq_model})...")
                result = await self._analyze_with_groq_2pass(flow_api_name, flow_label, process_type, flow_xml)
                elapsed_ms = int((time.perf_counter() - start_time) * 1000)
                result.update({
                    "flow_api_name": flow_api_name,
                    "model_used": settings.groq_model,
                    "processing_time_ms": elapsed_ms
                })
                return _normalize_analysis_response(result)
            except Exception as e:
                logger.error(f"Fallback LLM (Groq 2-Pass) failed: {e}.")

        # 3. Offline Mock Fallback
        logger.info(f"Using mock LLM analysis fallback for flow '{flow_api_name}'.")
        elapsed_ms = int((time.perf_counter() - start_time) * 1000)
        res = MOCK_ANALYSIS_RESPONSE.copy()
        res.update({
            "flow_api_name": flow_api_name,
            "model_used": "mock-llm-engine",
            "tokens_used": 1250,
            "processing_time_ms": elapsed_ms
        })
        return _normalize_analysis_response(res)


    async def _analyze_with_gemini_2pass(
        self,
        flow_api_name: str,
        flow_label: str,
        process_type: str,
        flow_xml: str
    ) -> dict[str, Any]:
        import google.generativeai as genai
        genai.configure(api_key=settings.gemini_api_key)
        model = genai.GenerativeModel(
            model_name=settings.gemini_model,
            generation_config=genai.GenerationConfig(
                response_mime_type="application/json",
                temperature=settings.llm_temperature,
                max_output_tokens=settings.llm_max_tokens
            )
        )

        # PASS 1: Extract Flow Narrative Details & Key Steps
        prompt1 = PASS1_USER_PROMPT_TEMPLATE.format(
            flow_api_name=flow_api_name,
            flow_label=flow_label,
            process_type=process_type,
            flow_xml=flow_xml
        )
        response1 = await model.generate_content_async([PASS1_DETAILS_SYSTEM_PROMPT, prompt1])
        parsed1 = extract_json_from_response(response1.text)
        summary_text = parsed1.get("summary") or parsed1.get("summary_markdown") or ""
        key_steps = parsed1.get("key_steps", [])

        # PASS 2: Agentic Looping for Mermaid Generation (with CLI validation & exit clauses)
        prompt2 = PASS2_USER_PROMPT_TEMPLATE.format(
            flow_api_name=flow_api_name,
            flow_label=flow_label,
            flow_summary=summary_text,
            flow_xml=flow_xml
        )

        mermaid_code = ""
        total_tokens2 = 0
        max_retries = 3
        last_error = None

        for attempt in range(1, max_retries + 1):
            current_prompt = prompt2
            if last_error:
                current_prompt += f"\n\nCRITICAL FIX REQUIRED: Previous attempt failed validation with error: '{last_error}'. Please output strictly valid Mermaid flowchart code."

            response2 = await model.generate_content_async([PASS2_MERMAID_SYSTEM_PROMPT, current_prompt])
            parsed2 = extract_json_from_response(response2.text)
            candidate_code = parsed2.get("mermaid") or parsed2.get("mermaid_diagram") or ""
            total_tokens2 += getattr(response2, "usage_metadata", None).total_token_count if hasattr(response2, "usage_metadata") else 1500

            # EXIT CLAUSE 1: Official Mermaid CLI Validation Check
            is_valid, err = await validate_mermaid_with_cli(candidate_code)
            if is_valid:
                logger.info(f"Pass 2 Agentic Loop succeeded on attempt {attempt}/{max_retries} for flow '{flow_api_name}'.")
                mermaid_code = candidate_code.strip()
                break
            else:
                logger.warning(f"Pass 2 Agentic Loop attempt {attempt}/{max_retries} failed CLI validation: {err}")
                last_error = err

        # EXIT CLAUSE 2: Max Retries Cap Exceeded -> Fallback Sanitization
        if not mermaid_code:
            logger.warning(f"Pass 2 Agentic Loop hit max retries ({max_retries}). Applying fallback sanitizer.")
            mermaid_code = sanitize_mermaid_code(candidate_code)

        tokens1 = getattr(response1, "usage_metadata", None).total_token_count if hasattr(response1, "usage_metadata") else 2000

        return {
            "summary_markdown": summary_text,
            "mermaid_diagram": mermaid_code,
            "mermaid_code": mermaid_code,
            "key_steps": key_steps,
            "tokens_used": tokens1 + total_tokens2
        }


    async def _analyze_with_groq_2pass(
        self,
        flow_api_name: str,
        flow_label: str,
        process_type: str,
        flow_xml: str
    ) -> dict[str, Any]:
        from openai import AsyncOpenAI
        client = AsyncOpenAI(
            api_key=settings.groq_api_key,
            base_url="https://api.groq.com/openai/v1"
        )

        # PASS 1: Details Narrative
        prompt1 = PASS1_USER_PROMPT_TEMPLATE.format(
            flow_api_name=flow_api_name,
            flow_label=flow_label,
            process_type=process_type,
            flow_xml=flow_xml
        )
        response1 = await client.chat.completions.create(
            model=settings.groq_model,
            messages=[
                {"role": "system", "content": PASS1_DETAILS_SYSTEM_PROMPT},
                {"role": "user", "content": prompt1}
            ],
            temperature=settings.llm_temperature,
            response_format={"type": "json_object"},
            max_tokens=settings.llm_max_tokens
        )
        parsed1 = extract_json_from_response(response1.choices[0].message.content)
        summary_text = parsed1.get("summary") or parsed1.get("summary_markdown") or ""
        key_steps = parsed1.get("key_steps", [])

        # PASS 2: Agentic Looping for Mermaid Generation (with validation & exit clauses)
        prompt2 = PASS2_USER_PROMPT_TEMPLATE.format(
            flow_api_name=flow_api_name,
            flow_label=flow_label,
            flow_summary=summary_text,
            flow_xml=flow_xml
        )

        mermaid_code = ""
        total_tokens2 = 0
        max_retries = 3
        last_error = None

        for attempt in range(1, max_retries + 1):
            messages = [
                {"role": "system", "content": PASS2_MERMAID_SYSTEM_PROMPT},
                {"role": "user", "content": prompt2}
            ]
            if last_error:
                messages.append({"role": "user", "content": f"CRITICAL FIX REQUIRED: Previous attempt failed validation with error: '{last_error}'. Please output strictly valid Mermaid flowchart code."})

            response2 = await client.chat.completions.create(
                model=settings.groq_model,
                messages=messages,
                temperature=settings.llm_temperature,
                response_format={"type": "json_object"},
                max_tokens=settings.llm_max_tokens
            )
            parsed2 = extract_json_from_response(response2.choices[0].message.content)
            candidate_code = parsed2.get("mermaid") or parsed2.get("mermaid_diagram") or ""
            total_tokens2 += response2.usage.total_tokens if response2.usage else 1500

            # EXIT CLAUSE 1: Official Mermaid CLI Validation Check
            is_valid, err = await validate_mermaid_with_cli(candidate_code)
            if is_valid:
                logger.info(f"Groq Pass 2 Agentic Loop succeeded on attempt {attempt}/{max_retries} for flow '{flow_api_name}'.")
                mermaid_code = candidate_code.strip()
                break
            else:
                logger.warning(f"Groq Pass 2 Agentic Loop attempt {attempt}/{max_retries} failed CLI validation: {err}")
                last_error = err


        # EXIT CLAUSE 2: Max Retries Cap Exceeded -> Fallback Sanitization
        if not mermaid_code:
            logger.warning(f"Groq Pass 2 Agentic Loop hit max retries ({max_retries}). Applying fallback sanitizer.")
            mermaid_code = sanitize_mermaid_code(candidate_code)

        t1 = response1.usage.total_tokens if response1.usage else 2000

        return {
            "summary_markdown": summary_text,
            "mermaid_diagram": mermaid_code,
            "mermaid_code": mermaid_code,
            "key_steps": key_steps,
            "tokens_used": t1 + total_tokens2
        }


flow_analyzer = FlowAnalyzer()

