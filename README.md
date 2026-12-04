# AI HR Assistant (Kryptos Info Sys)

Enterprise AI-powered HR Assistant that combines **Static Policy Document RAG** (via PostgreSQL pgvector & Google Gemini Embeddings) with **Dynamic Live HRMS Portal Integration** (via FastMCP tools & Live Portal APIs for Leave Balances, WFH records, Attendance Regularization, and Payroll).

---

## 🏗️ Project Architecture

```
HR-Bot/
├── .env                       # Environment configuration secrets & endpoints
├── .gitignore                 # Standard Python, virtualenv & secret ignore rules
├── compose.yaml               # Docker Compose configuration for PostgreSQL + pgvector
├── config.py                  # Centralized configuration class & telemetry
├── ingest_policy_documents.py # Offline/Batch document ingestion script for RAG
├── main.py                    # Root FastAPI application & UI entrypoint
├── README.md                  # System documentation & usage guide
├── requirements.txt           # Unified dependency specifications
├── tests.py                   # Unified test runner
│
├── controllers/               # API route controllers (FastAPI routers)
│   ├── __init__.py
│   ├── chat.py                # AI HR Assistant chat endpoints (/chat/, /chat/query)
│   ├── employees.py           # Employee management CRUD routes (/employees/)
│   └── system.py              # Health check & system diagnostics (/health, /api/status)
│
├── documents/                 # Knowledge base documents
│   └── policies/              # Company policy documents (PDF, DOCX, TXT)
│
├── frontend/                  # Web interface
│   └── index.html             # Employee & HR self-service chat portal
│
├── models/                    # Data models & schemas
│   ├── __init__.py
│   ├── document_chunk.py      # SQLAlchemy pgvector DocumentChunk entity (768 dimensions)
│   ├── employee.py            # SQLAlchemy Department & Employee entities
│   └── schemas.py             # Pydantic schemas for requests, responses & chat payloads
│
├── services/                  # Business logic & integrations
│   ├── __init__.py
│   ├── ai_assistant.py        # Gemini 3.5 AI Assistant with native AFC & tool dispatch
│   ├── employee_service.py    # Employee CRUD operations
│   ├── hrms/                  # Live portal API integration
│   │   ├── __init__.py
│   │   ├── auth.py            # HRMS token verification & claims extraction
│   │   └── portal_client.py   # Asynchronous live HTTP client for portalapi.kryptosinfosys.com
│   ├── mcp/                   # FastMCP Server & tool implementations
│   │   ├── __init__.py
│   │   ├── server.py          # FastMCP server definition & registration
│   │   ├── managers/          # Leave, WFH, Regularization, and Permission managers
│   │   ├── models/            # Domain schemas for MCP tool inputs/outputs
│   │   └── tools/             # Leave, WFH, Regularization, and Permission tools
│   └── rag/                   # Retrieval-Augmented Generation pipeline
│       ├── __init__.py
│       ├── answer_service.py  # Gemini grounded answer generator
│       ├── chunker.py         # Section-aware document chunking
│       ├── document_loader.py # Multi-format document parser (PDF, DOCX, TXT)
│       ├── embedding_service.py # Vector embeddings via text-embedding-004 / gemini-embedding-001
│       ├── retrieval_service.py # Vector similarity search (Cosine similarity via pgvector)
│       ├── text_processor.py  # Text normalization and header cleanup
│       └── vector_store.py    # PostgreSQL pgvector storage manager
│
├── tests/                     # Test suite
│   ├── __init__.py
│   ├── test_ai_assistant.py
│   ├── test_answer_generation.py
│   ├── test_chat_api.py
│   ├── test_chunker.py
│   ├── test_document_loader.py
│   ├── test_embedding.py
│   ├── test_employee.py
│   ├── test_employee_crud.py
│   ├── test_gemini_speed.py
│   ├── test_retrieval.py
│   ├── test_role_summarization.py # Dual-role RBAC & attendance summarization tests
│   ├── test_text_processor.py
│   └── test_vector_storage.py
│
└── utils/                     # Shared cross-cutting utilities
    ├── __init__.py
    ├── auth_helper.py         # JWT claims parser & authorization extraction
    ├── database.py            # SQLAlchemy engine, session management & connection health
    └── document_utils.py      # File format validators and base64 decoders
```

---

## ⚡ Capabilities & Tools

The Assistant automatically classifies and executes queries using Gemini Function Calling:

1. **Static Policy Q&A (`search_company_policies`):**
   - Retrieves grounded company policies from PostgreSQL `document_chunks` using pgvector cosine distance.
   - Covers 11 policy domains: Annual Leave, Sick Leave, Parental Leave, WFH Guidelines, Code of Conduct, IT Acceptable Use, Performance Review, Grievance Redressal, Health & Safety, Compensation & Benefits, and Travel/Expense Reimbursement.

2. **Personal Leave Balances (`get_my_leave_balances`):**
   - Retrieves live leave balances (Casual Leave, Sick Leave, Earned Leave, etc.) from the live HRMS portal (`portalapi.kryptosinfosys.com`).

3. **Leave History (`get_my_leave_history`):**
   - Retrieves applied leave requests, dates, and approval statuses.

4. **Work From Home Records (`get_my_wfh_history`):**
   - Retrieves WFH applications, dates, and manager approvals.

5. **Attendance & Regularization (`get_my_pending_attendances`):**
   - Identifies missed punches, pending regularization requests, and attendance anomalies.

6. **Leave Days Calculator (`calculate_my_leave_days`):**
   - Calculates working days between two dates excluding weekends and public holidays.

7. **Payroll & Payslip Queries (`get_my_payslip`):**
   - Fetches recent payslips, gross pay, net take-home, deductions, and LOP (Loss of Pay) calculations.

8. **Role-Based Today's Attendance Summaries (`get_todays_attendance_overview`, `get_todays_leave_update`, `get_todays_wfh_update`):**
   - **Zero-Hardcoding RBAC:** Dynamically evaluates caller scope via live JWT claims and semantic role keywords without static role IDs.
   - **HR Role:** Organization/branch-wide summary of employees on leave and WFH today across departments.
   - **Reporting Manager Role:** Direct team daily attendance summary, highlighting pending approvals requiring manager action.
   - **Individual Role Gate:** Non-manager individual contributors are strictly prevented from accessing other employees' attendance data.

---

## 🚀 Setup & Installation

### 1. Prerequisites
- Python 3.11+
- PostgreSQL 16+ with the `pgvector` extension enabled (or run via Docker Compose)

### 2. Environment Configuration
Create a `.env` file in the root directory:

```env
# Google Gemini API
GEMINI_API_KEY=your_gemini_api_key
GEMINI_GENERATION_MODEL=gemini-3.5-flash-lite
GEMINI_EMBEDDING_MODEL=text-embedding-004

# PostgreSQL Database with pgvector
DATABASE_URL=postgresql+psycopg://hr_admin:local_dev_password@localhost:5433/hr_assistant

# Kryptos HRMS Portal Integration
HRMS_API_BASE_URL=https://portalapi.kryptosinfosys.com
HRMS_AUTH_TOKEN=your_jwt_auth_token
```

### 3. Install Dependencies
```powershell
pip install -r requirements.txt
```

### 4. Start the Database (Docker)
```powershell
docker compose up -d
```

### 5. Ingest Policy Documents
To parse, chunk, embed, and index all policy documents into pgvector:
```powershell
python ingest_policy_documents.py
```

### 6. Run the Application
Start the FastAPI server:
```powershell
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```
- Interactive Demo UI: [http://localhost:8000/](http://localhost:8000/) or `/demo`
- Swagger API Docs: [http://localhost:8000/docs](http://localhost:8000/docs)
- Health Check: [http://localhost:8000/health](http://localhost:8000/health)

---

## 🧪 Running Tests

Use the unified test runner `tests.py`:

```powershell
# Run a specific test
python tests.py test_document_loader
python tests.py test_chunker
python tests.py test_text_processor
python tests.py test_chat_api

# Run all test suites
python tests.py
```

