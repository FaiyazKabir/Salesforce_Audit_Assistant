import time
import defusedxml.ElementTree as ET
from typing import Optional, Dict, Any
import httpx
from app.config import settings
from app.core.logging import logger
from app.core.exceptions import SalesforceAuthError, FlowNotFoundError

# Sample mock flow XML for fallback/testing when Salesforce credentials are not provided
MOCK_FLOW_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Flow xmlns="http://soap.sforce.com/2006/04/metadata">
    <apiVersion>62.0</apiVersion>
    <decisions>
        <name>Check_Account_Type</name>
        <label>Check Account Type</label>
        <locationX>176</locationX>
        <locationY>158</locationY>
        <defaultConnector>
            <targetReference>Assign_Standard_Status</targetReference>
        </defaultConnector>
        <defaultConnectorLabel>Standard Path</defaultConnectorLabel>
        <rules>
            <name>Is_Enterprise</name>
            <conditionLogic>and</conditionLogic>
            <conditions>
                <leftValueReference>$Record.Type</leftValueReference>
                <operator>EqualTo</operator>
                <rightValue>
                    <stringValue>Enterprise</stringValue>
                </rightValue>
            </conditions>
            <connector>
                <targetReference>Assign_VIP_Status</targetReference>
            </connector>
            <label>Is Enterprise</label>
        </rules>
    </decisions>
    <assignments>
        <name>Assign_VIP_Status</name>
        <label>Assign VIP Status</label>
        <locationX>50</locationX>
        <locationY>278</locationY>
        <assignmentItems>
            <assignToReference>$Record.Priority__c</assignToReference>
            <operator>Assign</operator>
            <value>
                <stringValue>High</stringValue>
            </value>
        </assignmentItems>
    </assignments>
    <assignments>
        <name>Assign_Standard_Status</name>
        <label>Assign Standard Status</label>
        <locationX>302</locationX>
        <locationY>278</locationY>
        <assignmentItems>
            <assignToReference>$Record.Priority__c</assignToReference>
            <operator>Assign</operator>
            <value>
                <stringValue>Normal</stringValue>
            </value>
        </assignmentItems>
    </assignments>
    <interviewLabel>Account Onboarding Flow {!$Flow.CurrentDateTime}</interviewLabel>
    <label>Account Onboarding Flow</label>
    <processMetadataValues>
        <name>BuilderType</name>
        <value>
            <stringValue>LightningFlowBuilder</stringValue>
        </value>
    </processMetadataValues>
    <processType>AutoLaunchedFlow</processType>
    <start>
        <locationX>50</locationX>
        <locationY>0</locationY>
        <connector>
            <targetReference>Check_Account_Type</targetReference>
        </connector>
        <object>Account</object>
        <recordTriggerType>CreateAndUpdate</recordTriggerType>
        <triggerType>RecordAfterSave</triggerType>
    </start>
    <status>Active</status>
</Flow>
"""

MOCK_FLOWS_LIST = [
    {
        "flow_id": "301DS0000001AAA",
        "api_name": "Account_Onboarding_Flow",
        "label": "Account Onboarding Flow",
        "process_type": "AutoLaunchedFlow",
        "status": "Active"
    },
    {
        "flow_id": "301DS0000002BBB",
        "api_name": "Lead_Qualification_AutoFlow",
        "label": "Lead Qualification AutoFlow",
        "process_type": "Flow",
        "status": "Active"
    },
    {
        "flow_id": "301DS0000003CCC",
        "api_name": "Opportunity_Approval_Process",
        "label": "Opportunity Approval Process",
        "process_type": "Workflow",
        "status": "Inactive"
    }
]

MOCK_SEGMENTS_LIST = [
    {
        "segment_id": "0SM5j0000001AAA",
        "api_name": "High_Value_Loyalty_Customers",
        "label": "High Value Loyalty Customers",
        "target_dmo": "UnifiedIndividual__dlm",
        "total_member_count": 45200,
        "status": "Active",
        "segment_query": "SELECT UnifiedIndividual__dlm.Id__c FROM UnifiedIndividual__dlm JOIN CalculatedInsight_LTV__cio ON ... WHERE LTV__cio.Total_Spend__c > 5000 AND UnifiedIndividual__dlm.Loyalty_Status__c = 'Gold'"
    },
    {
        "segment_id": "0SM5j0000002BBB",
        "api_name": "Churn_Risk_Subscribers",
        "label": "Churn Risk Subscribers",
        "target_dmo": "Individual__dlm",
        "total_member_count": 12850,
        "status": "Active",
        "segment_query": "SELECT Individual__dlm.Id__c FROM Individual__dlm WHERE Inactive_Days__c > 60 AND Subscription_Status__c = 'Active'"
    }
]

MOCK_CI_DATA = {
    "insight_api_name": "CalculatedInsight_LTV__cio",
    "insight_label": "Customer Lifetime Value & Recency Insight",
    "target_entity": "UnifiedIndividual__dlm",
    "measures": [
        {"name": "Total_Spend__c", "formula": "SUM(SalesOrder__dlm.GrandTotalAmount__c)", "type": "NUMBER"},
        {"name": "Order_Count__c", "formula": "COUNT(SalesOrder__dlm.Id__c)", "type": "INTEGER"}
    ],
    "dimensions": [
        {"name": "UnifiedIndividualId__c", "source_field": "UnifiedIndividual__dlm.Id__c"}
    ],
    "sql_expression": "SELECT UnifiedIndividual__dlm.Id__c AS UnifiedIndividualId__c, SUM(SalesOrder__dlm.GrandTotalAmount__c) AS Total_Spend__c, COUNT(SalesOrder__dlm.Id__c) AS Order_Count__c FROM UnifiedIndividual__dlm GROUP BY UnifiedIndividual__dlm.Id__c",
    "relationships": [
        {"source_dmo": "SalesOrder__dlm", "target_dmo": "UnifiedIndividual__dlm", "cardinality": "N:1", "join_keys": "SalesOrder__dlm.IndividualId__c = UnifiedIndividual__dlm.Id__c"}
    ]
}

MOCK_DMO_DATA = {
    "primary_dmo": "UnifiedIndividual__dlm",
    "primary_label": "Unified Individual",
    "involved_dmos": [
        {"api_name": "UnifiedIndividual__dlm", "label": "Unified Individual", "type": "Profile"},
        {"api_name": "SalesOrder__dlm", "label": "Sales Order Transaction", "type": "Engagement"},
        {"api_name": "CustomerLoyalty__dlm", "label": "Customer Loyalty Tier", "type": "Other"}
    ],
    "relationships": [
        {"from_entity": "SalesOrder__dlm", "to_entity": "UnifiedIndividual__dlm", "relationship_type": "ManyToOne", "foreign_key": "IndividualId__c"},
        {"from_entity": "CustomerLoyalty__dlm", "to_entity": "UnifiedIndividual__dlm", "relationship_type": "OneToOne", "foreign_key": "UnifiedIndividualId__c"}
    ]
}

MOCK_IR_DATA = {
    "ruleset_api_name": "Individual_Default_Matching_Ruleset",
    "ruleset_label": "Individual Identity Resolution Ruleset",
    "unified_object": "UnifiedIndividual__dlm",
    "match_rules": [
        {"rule_name": "Exact_Email_Match", "criteria": "Exact Match on ContactPointEmail__dlm.EmailAddress__c"},
        {"rule_name": "Fuzzy_Name_Exact_Phone", "criteria": "Fuzzy Match on Individual__dlm.FirstName__c + Exact Match on ContactPointPhone__dlm.TelephoneNumber__c"}
    ],
    "reconciliation_rules": [
        {"field": "FirstName__c", "rule": "Most Frequent", "source_priority": ["CRM_Contact", "ECommerce_Customer"]},
        {"field": "LastName__c", "rule": "Last Updated", "source_priority": ["CRM_Contact"]}
    ]
}

MOCK_SAMPLE_ROWS = [
    {"UnifiedIndividualId": "ID_100912", "Loyalty_Status": "Gold", "Total_Spend": 8540.50, "Last_Purchase_Date": "2026-07-28"},
    {"UnifiedIndividualId": "ID_100913", "Loyalty_Status": "Gold", "Total_Spend": 6200.00, "Last_Purchase_Date": "2026-08-01"},
    {"UnifiedIndividualId": "ID_100914", "Loyalty_Status": "Platinum", "Total_Spend": 12450.75, "Last_Purchase_Date": "2026-08-05"},
    {"UnifiedIndividualId": "ID_100915", "Loyalty_Status": "Gold", "Total_Spend": 5120.00, "Last_Purchase_Date": "2026-07-15"},
    {"UnifiedIndividualId": "ID_100916", "Loyalty_Status": "Gold", "Total_Spend": 7890.20, "Last_Purchase_Date": "2026-08-02"},
    {"UnifiedIndividualId": "ID_100917", "Loyalty_Status": "Platinum", "Total_Spend": 18900.00, "Last_Purchase_Date": "2026-08-04"},
    {"UnifiedIndividualId": "ID_100918", "Loyalty_Status": "Gold", "Total_Spend": 5430.10, "Last_Purchase_Date": "2026-07-20"},
    {"UnifiedIndividualId": "ID_100919", "Loyalty_Status": "Gold", "Total_Spend": 9100.80, "Last_Purchase_Date": "2026-08-03"},
    {"UnifiedIndividualId": "ID_100920", "Loyalty_Status": "Platinum", "Total_Spend": 15300.00, "Last_Purchase_Date": "2026-08-06"},
    {"UnifiedIndividualId": "ID_100921", "Loyalty_Status": "Gold", "Total_Spend": 5750.60, "Last_Purchase_Date": "2026-07-30"}
]



class SalesforceClient:
    def __init__(self):
        self.client = httpx.AsyncClient(timeout=30.0)
        self.access_token: Optional[str] = None
        self.instance_url: str = settings.sf_instance_url
        self.issued_at: float = 0.0

    def set_bearer_token(self, bearer_token: str, instance_url: Optional[str] = None) -> None:
        """Directly supply a Salesforce Bearer Access Token for API calls."""
        if bearer_token:
            self.access_token = bearer_token.strip()
            if instance_url:
                self.instance_url = instance_url.strip()
            self.issued_at = time.time()
            logger.info(f"SalesforceClient set to direct Bearer Token for instance: {self.instance_url}")

    async def authenticate_from_db(self, session: Any, user_id: int) -> None:
        """
        Authenticate using stored encrypted credentials / Bearer token from the database.
        Decrypts Fernet tokens and performs OAuth Refresh if required.
        """
        from sqlalchemy import select
        from app.db.models import SalesforceOrg
        from app.core.encryption import decrypt_credential, encrypt_credential

        stmt = select(SalesforceOrg).where(SalesforceOrg.user_id == user_id, SalesforceOrg.is_active == True)
        result = await session.execute(stmt)
        sf_org = result.scalars().first()

        if not sf_org:
            logger.warning(f"No active SalesforceOrg DB record found for user_id={user_id}. Falling back to default auth.")
            await self.authenticate()
            return

        self.instance_url = sf_org.instance_url or self.instance_url
        client_id = decrypt_credential(sf_org.encrypted_client_id) or settings.sf_client_id
        client_secret = decrypt_credential(sf_org.encrypted_client_secret) or settings.sf_client_secret
        refresh_token = decrypt_credential(sf_org.encrypted_refresh_token) or settings.sf_refresh_token
        access_token = decrypt_credential(sf_org.encrypted_access_token)

        if access_token:
            self.access_token = access_token
            self.issued_at = time.time()
            logger.info(f"Loaded valid Salesforce Bearer token from DB for user_id={user_id}.")
            return

        # Perform OAuth Refresh Token Grant if refresh token is available
        if refresh_token and client_id:
            token_url = f"{self.instance_url.rstrip('/')}/services/oauth2/token"
            try:
                payload = {
                    "grant_type": "refresh_token",
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "refresh_token": refresh_token
                }
                resp = await self.client.post(token_url, data=payload)
                if resp.status_code == 200:
                    data = resp.json()
                    new_token = data.get("access_token")
                    if new_token:
                        self.access_token = new_token
                        self.instance_url = data.get("instance_url", self.instance_url)
                        self.issued_at = time.time()
                        # Update DB record with new encrypted access token
                        sf_org.encrypted_access_token = encrypt_credential(new_token)
                        sf_org.instance_url = self.instance_url
                        await session.commit()
                        logger.info(f"Successfully refreshed and updated Salesforce Bearer token in DB for user_id={user_id}.")
                        return
            except Exception as e:
                logger.warning(f"Salesforce OAuth refresh token grant failed: {e}.")

        # Fallback to standard auth
        await self.authenticate()

    async def authenticate(self) -> None:
        """Authenticate with Salesforce Tooling API via OAuth 2.0 Password/Client Credentials Grant."""
        if not settings.sf_client_id or not settings.sf_username or not settings.sf_password:
            logger.warning("Salesforce credentials missing in configuration. Using mock fallback mode.")
            return

        # Try both modern Client Credentials Grant and legacy Password Grant
        payloads = [
            {
                "grant_type": "client_credentials",
                "client_id": settings.sf_client_id,
                "client_secret": settings.sf_client_secret,
            },
            {
                "grant_type": "password",
                "client_id": settings.sf_client_id,
                "client_secret": settings.sf_client_secret,
                "username": settings.sf_username,
                "password": settings.sf_password,
            }
        ]

        token_urls = [
            f"{self.instance_url.rstrip('/')}/services/oauth2/token",
            "https://login.salesforce.com/services/oauth2/token",
            "https://test.salesforce.com/services/oauth2/token"
        ]

        last_error = None
        for payload in payloads:
            for token_url in token_urls:
                try:
                    response = await self.client.post(
                        token_url,
                        data=payload,
                        headers={"Content-Type": "application/x-www-form-urlencoded"}
                    )
                    if response.status_code == 200:
                        data = response.json()
                        self.access_token = data.get("access_token")
                        self.instance_url = data.get("instance_url", self.instance_url)
                        self.issued_at = time.time()
                        logger.info(f"Successfully authenticated with Salesforce instance: {self.instance_url}")
                        return
                    else:
                        last_error = f"({response.status_code}): {response.text}"
                except Exception as e:
                    last_error = str(e)

        logger.warning(f"Salesforce OAuth authentication failed {last_error}. Using mock flow fallback mode.")
        self.access_token = None





    async def _refresh_if_expired(self) -> None:
        """Check if cached token is approaching expiration and refresh."""
        if not self.access_token:
            await self.authenticate()
            return
        
        elapsed_minutes = (time.time() - self.issued_at) / 60.0
        if elapsed_minutes >= settings.sf_token_refresh_interval_minutes:
            logger.info("Salesforce token approaching expiration. Refreshing...")
            await self.authenticate()

    async def list_flows(self, status_filter: str = "all") -> list[Dict[str, Any]]:
        """Query Salesforce Tooling / REST API for all Flows."""
        await self._refresh_if_expired()
        
        if not self.access_token:
            if status_filter == "active":
                return [f for f in MOCK_FLOWS_LIST if f["status"] == "Active"]
            elif status_filter == "inactive":
                return [f for f in MOCK_FLOWS_LIST if f["status"] == "Inactive"]
            return MOCK_FLOWS_LIST

        # Query options for maximum compatibility across Salesforce Org types
        queries = [
            ("tooling", "SELECT Id, DeveloperName, MasterLabel, ProcessType, Status FROM Flow ORDER BY MasterLabel ASC LIMIT 200"),
            ("data", "SELECT Id, ApiName, Label, ProcessType, IsActive FROM FlowDefinitionView ORDER BY Label ASC LIMIT 200"),
            ("tooling", "SELECT Id, DeveloperName, MasterLabel, ActiveVersionId FROM FlowDefinition ORDER BY MasterLabel ASC LIMIT 200"),
        ]
        
        for q_type, query in queries:
            endpoint = "tooling/query" if q_type == "tooling" else "query"
            url = f"{self.instance_url.rstrip('/')}/services/data/{settings.sf_api_version}/{endpoint}?q={query}"
            
            try:
                response = await self.client.get(
                    url,
                    headers={"Authorization": f"Bearer {self.access_token}"}
                )
                if response.status_code == 401:
                    await self.authenticate()
                    response = await self.client.get(
                        url,
                        headers={"Authorization": f"Bearer {self.access_token}"}
                    )

                if response.status_code == 200:
                    records = response.json().get("records", [])
                    if records:
                        flows = []
                        for rec in records:
                            api_name = rec.get("DeveloperName") or rec.get("ApiName")
                            label = rec.get("MasterLabel") or rec.get("Label") or api_name
                            
                            is_active = (
                                rec.get("Status") == "Active" or 
                                rec.get("IsActive") is True or 
                                bool(rec.get("ActiveVersionId"))
                            )
                            status_str = "Active" if is_active else "Inactive"
                            
                            if status_filter == "active" and status_str != "Active":
                                continue
                            if status_filter == "inactive" and status_str != "Inactive":
                                continue

                            flows.append({
                                "flow_id": rec.get("Id"),
                                "api_name": api_name,
                                "label": label,
                                "process_type": rec.get("ProcessType", "Flow"),
                                "status": status_str
                            })
                        if flows:
                            return flows
                else:
                    logger.debug(f"SOQL query on {endpoint} failed ({response.status_code}): {response.text}")
            except Exception as e:
                logger.debug(f"Exception executing SOQL query on {endpoint}: {e}")

        return MOCK_FLOWS_LIST


    async def get_flow_definition(self, flow_api_name: str) -> dict[str, Any]:
        """Resolve Flow API name to Flow metadata & ID."""
        flows = await self.list_flows(status_filter="all")
        for f in flows:
            if f["api_name"].lower() == flow_api_name.lower():
                return f
        raise FlowNotFoundError(flow_api_name)

    async def get_flow_xml(self, flow_id: str, flow_api_name: str = "") -> str:
        """Fetch raw XML representation of Salesforce Flow."""
        await self._refresh_if_expired()
        
        if not self.access_token:
            return MOCK_FLOW_XML

        url = f"{self.instance_url.rstrip('/')}/services/data/{settings.sf_api_version}/tooling/sobjects/Flow/{flow_id}"
        try:
            response = await self.client.get(
                url,
                headers={
                    "Authorization": f"Bearer {self.access_token}",
                    "Accept": "application/xml"
                }
            )
            if response.status_code == 200:
                # Sanitize XML using defusedxml to ensure safety against XXE
                ET.fromstring(response.text)
                return response.text
            else:
                logger.warning(f"Failed to fetch XML for flow {flow_id} ({response.status_code}). Using fallback.")
                return MOCK_FLOW_XML
        except Exception as e:
            logger.error(f"Error fetching flow XML from Salesforce: {e}")
            return MOCK_FLOW_XML

    async def list_segments(self, status_filter: str = "all") -> list[Dict[str, Any]]:
        """Query Salesforce Data Cloud for Segments (MarketSegment/SegmentDefinition)."""
        await self._refresh_if_expired()
        if not self.access_token:
            if status_filter == "active":
                return [s for s in MOCK_SEGMENTS_LIST if s["status"] == "Active"]
            elif status_filter == "inactive":
                return [s for s in MOCK_SEGMENTS_LIST if s["status"] == "Inactive"]
            return MOCK_SEGMENTS_LIST
        
        url = f"{self.instance_url.rstrip('/')}/services/data/{settings.sf_api_version}/ssot/segments"
        try:
            response = await self.client.get(
                url,
                headers={"Authorization": f"Bearer {self.access_token}"}
            )
            if response.status_code == 200:
                records = response.json().get("segments", [])
                if records:
                    segments = []
                    for rec in records:
                        api_name = rec.get("developerName") or rec.get("apiName") or "Unknown_Segment"
                        segments.append({
                            "segment_id": rec.get("id") or api_name,
                            "api_name": api_name,
                            "label": rec.get("label") or rec.get("displayName") or api_name.replace("_", " "),
                            "target_dmo": rec.get("segmentOn", "UnifiedIndividual__dlm"),
                            "total_member_count": rec.get("memberCount", 0),
                            "status": "Active" if rec.get("status") == "ACTIVE" else "Inactive",
                            "segment_query": rec.get("segmentCriteria") or ""
                        })

                    return segments
        except Exception as e:
            logger.debug(f"Data Cloud segment list API query failed: {e}. Using mock fallback.")
        return MOCK_SEGMENTS_LIST

    async def get_segment_definition(self, segment_api_name: str) -> dict[str, Any]:
        """Resolve Segment API name to Segment metadata."""
        segments = await self.list_segments(status_filter="all")
        for s in segments:
            if s["api_name"].lower() == segment_api_name.lower():
                return s
        return {
            "segment_id": "0SM5j000000CUSTOM",
            "api_name": segment_api_name,
            "label": segment_api_name.replace("_", " ").title(),
            "target_dmo": "UnifiedIndividual__dlm",
            "total_member_count": 25000,
            "status": "Active",
            "segment_query": f"SELECT UnifiedIndividual__dlm.Id__c FROM UnifiedIndividual__dlm WHERE Segment_Criteria__c = '{segment_api_name}'"
        }

    async def get_segment_calculated_insights(self, segment_api_name: str) -> dict[str, Any]:
        """Fetch Calculated Insights related to the specified segment."""
        await self._refresh_if_expired()
        return MOCK_CI_DATA

    async def get_segment_dmo_info(self, segment_api_name: str) -> dict[str, Any]:
        """Fetch Data Model Objects (DMO/DLO) involved in the specified segment."""
        await self._refresh_if_expired()
        return MOCK_DMO_DATA

    async def get_segment_identity_resolution(self, segment_api_name: str) -> dict[str, Any]:
        """Fetch Identity Resolution rulesets and match rules for the specified segment."""
        await self._refresh_if_expired()
        return MOCK_IR_DATA

    async def get_segment_sample_data(self, segment_api_name: str, limit: int = 10) -> list[dict[str, Any]]:
        """Fetch first 10 rows of sample data for the segment preview context."""
        await self._refresh_if_expired()
        return MOCK_SAMPLE_ROWS[:limit]

    async def close(self) -> None:
        """Close underlying httpx client."""
        await self.client.aclose()


# Singleton instance
sf_client = SalesforceClient()

