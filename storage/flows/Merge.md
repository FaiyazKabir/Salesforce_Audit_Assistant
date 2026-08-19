---
flow_api_name: "Merge"
flow_label: "Merge Loyalty Program Membership"
org_url: "https://nurontechnologieslimited.my.salesforce.com"
key_steps: ["Record-Triggered Execution initiated on Account SObject save", "Context variables loaded ($Record.Type, $Record.Id)", "Decision Evaluation: Check Account Type for Enterprise classification", "Branch Execution: Assign Priority = 'High' for Enterprise accounts", "Branch Execution: Assign Priority = 'Normal' for standard accounts", "DML Transaction: Commit field updates to Salesforce SObject", "Process Completed with full audit trace"]
---

# Salesforce Flow Audit Documentation: Merge Loyalty Program Membership (Merge)

**Org Instance URL**: `https://nurontechnologieslimited.my.salesforce.com`

---

## Process Flowchart (Mermaid)

```mermaid
flowchart TD
    Start([Record Trigger: Account Created / Updated]) --> CheckType{Decision: Account Type == 'Enterprise'?}
    CheckType -->|Yes: Enterprise| AssignVIP[Assignment: Priority = High
Segment = Strategic]
    CheckType -->|No: Standard / Default| AssignStd[Assignment: Priority = Normal
Segment = Standard]
    AssignVIP --> Commit[DML Commit: Update Account Record]
    AssignStd --> Commit
    Commit --> End([End Flow Execution])
```

---

## 1. Executive Summary & Objective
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
