# LinkedIn AI MCP Server

A production-quality, modular, and secure Model Context Protocol (MCP) server that acts as a personal AI-powered LinkedIn assistant. Built with **FastMCP**, **Pydantic v2**, **SQLite**, and **Fernet encryption**, providing **127 MCP tools**, a local approval page, a background runner, an AI intelligence layer (Ollama/OpenAI with deterministic stub fallback), and an OAuth 2.0 authorization flow.

---

## Architecture & Features

- **Strict Separation of Concerns**: Clean layering across `src/config.py`, `src/database.py`, `src/auth/`, `src/models/`, `src/services/`, `src/automation/`, `src/integrations/`, `src/utils/`, and `src/tools/`.
- **Zero Scraping & Full Compliance**: Relies exclusively on official OAuth 2.0 and API patterns, and says so when something is not available.
- **Encrypted Token Storage**: OAuth access tokens are encrypted at rest using `cryptography.fernet` and are **never** exposed to the LLM.
- **Local Persistence**: SQLite database tracks job applications, saved jobs, networking notes, content drafts, approvals, published posts, scheduled tasks, imported connections and messages, inbox events, and audit logs.
- **PIN-signed approvals**: An approval only counts if it carries an Ed25519 signature made with a key encrypted under your PIN. There is deliberately **no MCP tool that can approve** anything.
- **AI Intelligence Layer**: Supports local LLMs via Ollama and OpenAI-compatible APIs, with deterministic stub fallbacks for offline development.
- **STDIO Transport**: Fully compatible with Claude Desktop and other MCP clients.

---

## Project Structure

```
linkedin-mcp-server/
├── server.py                 # MCP server entry point (FastMCP + STDIO)
├── runner.py                 # Approval page, scheduled posts and routines, without Claude
├── src/
│   ├── config.py             # Pydantic Settings configuration
│   ├── database.py           # SQLite persistence layer
│   ├── permissions.py        # Scopes, approval levels, capability matrix
│   ├── auth/
│   │   ├── oauth.py          # LinkedIn OAuth 2.0 authorization code grant
│   │   └── token_manager.py  # Encrypted token storage (Fernet)
│   ├── models/
│   │   ├── profile.py        # Profile Pydantic models & validators
│   │   ├── jobs.py           # Job search & application models
│   │   └── applications.py   # Application tracking models
│   ├── automation/
│   │   ├── approval_auth.py  # PIN-protected approval signing (Ed25519 + scrypt)
│   │   ├── approval_page.py  # Local web page at 127.0.0.1:8787
│   │   ├── approvals.py      # Content-bound Level 1-4 approval engine
│   │   ├── scheduler.py      # Safe routine scheduler (APScheduler + SQLite)
│   │   └── workflows.py      # Multi-step workflow engine
│   ├── integrations/
│   │   ├── linkedin_client.py# REST client (Bearer, versioned /rest calls)
│   │   ├── posts_api.py      # Publishing, editing, comments, likes
│   │   ├── invitations_api.py# Reports that invitations are not public
│   │   ├── profile_api.py    # Profile reader
│   │   ├── analytics_api.py  # Analytics reader
│   │   ├── messaging_api.py  # Reports that messaging is not public
│   │   └── email_account.py  # Your mailbox over SMTP/IMAP, encrypted login
│   ├── services/
│   │   ├── background_service.py     # One tick: posts, emails, mailbox, routines
│   │   ├── browser_service.py        # Visible browser window with hard limits
│   │   ├── company_contact.py        # Shared address finder (careers@, hr@)
│   │   ├── email_outreach_service.py # Approved emails with automatic follow-ups
│   │   ├── linkedin_import.py        # Import your own LinkedIn data archive
│   │   ├── mailbox_service.py        # LinkedIn notification emails and replies
│   │   ├── outreach_service.py       # Queue the user sends by hand
│   │   ├── publishing_service.py     # Publishing, scheduling, editing posts
│   │   ├── linkedin_api.py           # LinkedIn API client wrapper
│   │   ├── ai_service.py             # Ollama/OpenAI AI generation wrapper
│   │   ├── discovery_service.py      # Public job boards, companies, web search
│   │   ├── monitoring_service.py     # Health checks, reports, notifications
│   │   └── workflow_engine.py        # Automated task scheduling & deduplication
│   ├── utils/
│   │   ├── net.py            # Blocks LinkedIn, this computer, and home networks
│   │   ├── uploads.py        # Only files from data/uploads can be sent
│   │   ├── logger.py         # Logging setup
│   │   ├── security.py       # Input hardening helpers
│   │   └── validators.py     # URN & input validation
│   └── tools/                # 127 MCP tools
│       ├── profile.py        # Profile & headline/about generation
│       ├── jobs.py           # Job search, matching & tracking
│       ├── applications.py   # Application lifecycle management
│       ├── networking.py     # CRM, outreach queue, archive import
│       ├── content.py        # Post creation & engagement strategy
│       ├── analytics.py      # Profile & content analytics
│       ├── research.py       # Company & industry research
│       ├── discovery.py      # Job boards, companies, public web leads
│       ├── approvals.py      # Approvals, publishing, scheduling, interactions
│       ├── mail_outreach.py  # Email outreach and LinkedIn activity
│       ├── browser.py        # Visible browser window tools
│       ├── scheduler.py      # Safe autonomous routines
│       ├── orchestration.py  # Natural-language goal to multi-step plan
│       ├── monitoring.py     # Health, reports, notifications, backups
│       └── oauth.py          # OAuth authorize/exchange/status
├── tests/                    # 204 tests (203 pass, 1 browser test skipped)
└── .env.example              # Environment variable template
```

---

## Installation & Setup

### 1. Prerequisites
- Python 3.11+ (tested on Python 3.14)
- `pip` package manager

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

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
LINKEDIN_TOKEN_STORAGE_PATH=./data/tokens.enc
DATABASE_URL=./data/linkedin_mcp.db
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3
USER_TIMEZONE=Asia/Kolkata
APPROVAL_PORT=8787
EMAIL_DAILY_LIMIT=20
SCHEDULED_POST_MAX_DELAY_MINUTES=120
LINKEDIN_API_VERSION=202611
```

---

## Running the Server

Start the MCP server over STDIO transport:
```bash
python server.py
```

---

## Approving, Scheduling and Sending (`runner.py`)

Claude can prepare actions but has no tool to approve them. You approve on a page that only your computer can open, with a PIN that Claude never sees.

```bash
python runner.py set-pin     # choose your PIN (never type it into a chat)
python runner.py install     # start the runner whenever you sign in to the computer
python runner.py status      # check the PIN, runner and LinkedIn login
```

Use `python runner.py run` to start it in a window instead, and `python runner.py uninstall` to undo the install. The page is at <http://127.0.0.1:8787/>.

- **Publish or edit a post**: ask Claude, then approve on the page. It goes out as soon as you approve.
- **Schedule a post**: ask Claude for a date and time, then approve. The runner publishes it at that time, also when Claude is closed. The computer must be on and online. A post more than 2 hours late is marked `missed` instead of published.
- **Messages and connection requests**: Claude queues them with `queue_outreach`. On the page, **Copy and open LinkedIn** copies the text and opens the profile. You press Send, then **I sent it**, which sets a follow-up reminder.
- **Comment on or like a post**: give Claude the post's link, then approve. This uses LinkedIn's official API. LinkedIn may refuse it for some apps; then nothing is posted and the page says so.
- **Unclear results**: if LinkedIn does not confirm a post, its status becomes `unknown` and it is not sent again. Check your profile first.

The PIN stops Claude while it can use only this server's tools. An AI that can also edit files or run commands on your computer could change this program.

### Automatic emails with follow-ups

```bash
python runner.py connect-email   # asks for your address and an app password
python runner.py forget-email    # deletes the saved login
```

For Gmail, turn on 2-Step Verification and create an app password at <https://myaccount.google.com/apppasswords>. Outlook and Hotmail do not accept app passwords, so use another mailbox and forward LinkedIn's emails to it.

Ask Claude to email someone and to add follow-ups. You approve the recipient and every text once, with your PIN. The runner then sends the first email and each follow-up when it is due.

- It looks for a reply just before every follow-up and stops when there is one, or when the address does not work.
- At most 20 emails go out in 24 hours (`EMAIL_DAILY_LIMIT`), at least a minute apart.
- To attach your resume, put the file in `data/uploads`. Claude can only use files from that folder.
- `find_company_contact` finds shared addresses such as careers@ on a company's own website. It leaves out personal addresses.
- `outreach_results` shows how many people replied.

### LinkedIn messages, invitations and profile views

LinkedIn gives apps like this one no access to your inbox, notifications or profile viewers, but it emails you about them. With your mailbox connected, the runner reads those emails every 5 minutes and Claude can use `list_linkedin_activity` and `contact_activity`.

- It only knows what LinkedIn emails you. Turn the emails on in LinkedIn under **Settings > Notifications**. Message text is often cut short.
- It reads emails from linkedin.com and answers from people you emailed, nothing else. LinkedIn's security emails are skipped. Nothing is marked as read, moved or deleted.
- Emails that your provider could not confirm as coming from LinkedIn are ignored.

### Browser

Claude can open websites in a Chrome or Edge window that you can see, read them, fill in job application forms and attach your resume. Without Chrome or Edge, run `python -m playwright install chromium`.

- You press the final button (Submit, Send, Pay) yourself, and you type passwords yourself.
- LinkedIn is blocked, because it bans automated use of its site. Your own computer and home network are blocked too.

### Import your inbox and connections

For your complete message history, import your own data export:

1. On LinkedIn: **Me > Settings & Privacy > Data privacy > Get a copy of your data**. Choose the larger archive to include messages.
2. Run `python runner.py import path/to/archive.zip`.

Claude can then use `list_inbox`, `get_conversation` and `search_professionals`. The data is as old as the export. Exports made since 20 December 2026 no longer include company, position or email address.

---

## What it can and cannot do

See [CAPABILITIES.md](CAPABILITIES.md) for the full list: every tool grouped by what runs automatically, what needs your PIN, what needs you to press the final button, and what is impossible (with reasons).

---

## What LinkedIn does not allow

- **Messages, invitations and profile writes**: no public API for standard apps. The server drafts them and puts them on your local page; you send them.
- **Job search API**: `/v2/jobSearch` returns 404 on standard apps, so discovery uses public job boards and company career pages.
- **Internal analytics** (impressions, follower growth, profile viewers): not exposed. Reports say `not_available_via_public_api` instead of inventing numbers.

---

## Running Tests

```bash
python -m pytest tests/ -v
```

The browser window test needs `BROWSER_EXECUTABLE` to point to Chrome or Chromium; it is skipped otherwise.
