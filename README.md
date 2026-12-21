# LinkedIn AI MCP Server

A production-quality, modular, and secure Model Context Protocol (MCP) server that acts as a personal AI-powered LinkedIn assistant. Built with **FastMCP 4.2.10**, **Pydantic v2**, **SQLite**, and **Fernet encryption**, providing 46 fully tested MCP tools across 7 functional categories, an AI intelligence layer (Ollama/OpenAI with deterministic stub fallback), and an OAuth 2.0 authorization flow.

---

## Architecture & Features

- **Strict Separation of Concerns**: Clean layering across `src/config.py`, `src/database.py`, `src/auth/`, `src/models/`, `src/services/`, and `src/tools/`.
- **Zero Scraping & Full Compliance**: Relies exclusively on official OAuth 2.0 and API patterns, with graceful mock/stub fallbacks when credentials or local LLMs are offline.
- **Encrypted Token Storage**: OAuth access tokens are encrypted at rest using `cryptography.fernet` and are **never** exposed to the LLM.
- **Local Persistence**: SQLite database tracks job applications, saved jobs, networking notes, content drafts, audit logs, and scheduled tasks.
- **AI Intelligence Layer**: Supports local LLMs via Ollama and OpenAI-compatible APIs, with robust deterministic stub fallbacks for offline development.
- **STDIO Transport**: Fully compatible with Claude Desktop and other MCP clients.

---

## Project Structure

```
linkedin-mcp-server/
├── server.py                 # MCP server entry point (FastMCP + STDIO)
├── src/
│   ├── config.py             # Pydantic Settings configuration
│   ├── database.py           # SQLite persistence layer
│   ├── auth/
│   │   ├── oauth.py          # LinkedIn OAuth 2.0 authorization code grant
│   │   └── token_manager.py  # Encrypted token storage (Fernet)
│   ├── models/
│   │   ├── profile.py        # Profile Pydantic models & validators
│   │   ├── jobs.py           # Job search & application models
│   │   └── applications.py   # Application tracking models
│   ├── services/
│   │   ├── linkedin_api.py   # LinkedIn API client (REST + mock fallback)
│   │   ├── ai_service.py     # Ollama/OpenAI AI generation wrapper
│   │   └── workflow_engine.py# Automated task scheduling & deduplication
│   └── tools/                # 46 MCP Tools across 7 categories
│       ├── profile.py        # Profile & headline/about generation (8 tools)
│       ├── jobs.py           # Job search, matching & tracking (8 tools)
│       ├── applications.py   # Application lifecycle management (6 tools)
│       ├── networking.py     # Connection notes & outreach tracking (6 tools)
│       ├── content.py        # Post creation & engagement strategy (6 tools)
│       ├── analytics.py      # Profile & content analytics (6 tools)
│       └── research.py       # Company & industry research (6 tools)
├── tests/
│   ├── conftest.py           # Shared test fixtures & path setup
│   ├── test_database.py      # Database CRUD tests
│   ├── test_token_manager.py # Encryption & token store tests
│   ├── test_oauth.py         # OAuth flow tests
│   ├── test_validators.py    # Input validation tests
│   ├── test_models.py        # Pydantic model validation tests
│   └── test_workflow_engine.py # Task scheduling & duplicate checks
└── .env.example              # Environment variable template
```

---

## Installation & Setup

### 1. Prerequisites
- Python 3.10+ (tested on Python 3.14)
- `pip` package manager

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```
*(Or install core dependencies directly: `fastmcp`, `pydantic`, `pydantic-settings`, `httpx`, `cryptography`, `python-dotenv`, `pytest`)*

### 3. Configuration
Copy `.env.example` to `.env` and configure your settings:
```bash
cp .env.example .env
```

```env
LINKEDIN_CLIENT_ID=your_client_id
LINKEDIN_CLIENT_SECRET=your_client_secret
LINKEDIN_REDIRECT_URI=http://localhost:8080/callback
LINKEDIN_TOKEN_ENCRYPTION_KEY=your_base64_encoded_32_byte_fernet_key
TOKEN_STORAGE_PATH=./data/tokens.enc
DATABASE_URL=./data/linkedin_mcp.db
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3
```

---

## Running the Server

Start the MCP server over STDIO transport:
```bash
python server.py
```

---

## Running Tests

Run the complete test suite (all 46 tests):
```bash
python -m pytest tests/ -v
```
