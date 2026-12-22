# Capabilities — what this server can and cannot do

127 MCP tools. Three tiers of action: things that run by themselves, things that need your PIN, and things that are impossible (by LinkedIn's rules or by design in this code).

- **Automatic (Level 1–2):** read, analyse, draft, save locally — no approval.
- **Needs your PIN (Level 3–4):** anything that reaches another person or the public internet.
- **Manual:** the final button stays with you.

Everything below is implemented in this repository. Nothing is marked "done" that only exists as a promise.

---

## ✅ What it can do automatically (no approval)

### Profile — 8 tools
| Tool | Notes |
|---|---|
| `get_my_profile`, `get_profile_information` | Reads **your own** profile. Needs a LinkedIn login. |
| `analyze_linkedin_profile`, `suggest_profile_improvements` | Analysis of text you provide or your own profile. |
| `generate_professional_headline`, `generate_professional_about_section`, `generate_profile_keywords` | AI writing (Ollama/OpenAI, deterministic stub without a provider). |
| `update_profile_information` | ⚠️ Validates and **prepares** the change only. LinkedIn blocks profile writes for standard apps, so it returns a manual-copy result. |

### Jobs — 11 tools
| Tool | Notes |
|---|---|
| `search_jobs`, `find_ai_internships`, `find_machine_learning_internships`, `find_data_science_jobs`, `find_remote_jobs` | Live listings from Remotive and Arbeitnow. No API key needed. Real listings only. |
| `filter_jobs_by_location`, `filter_jobs_by_experience`, `filter_jobs_by_salary` | Filter a list you already have. |
| `analyze_job_description` | AI extraction of requirements and level. |
| `match_resume_with_job`, `calculate_job_match_score` | AI score 0–100. Returns "no score" instead of a fake number when no LLM is reachable. |

### Applications — 9 tools (local tracking and preparation)
`save_job`, `track_job_application`, `update_application_status`, `get_saved_jobs`, `generate_cover_letter`, `generate_job_specific_resume`, `prepare_application_checklist`, `generate_application_followup`, `prepare_application`.

`prepare_application` chains job analysis → resume match → missing skills → cover letter → tailored resume → checklist. It never submits anything.

### Networking CRM and outreach queue — 19 tools
| Group | Tools |
|---|---|
| Contacts | `add_network_contact`, `batch_add_network_contacts`, `list_network_contacts`, `update_network_contact_stage`, `organize_connection_notes` |
| Relationship building | `draft_relationship_plan` (4-touch sequence, no job pitch), `log_and_draft_reply`, `get_daily_networking_queue` |
| Drafts | `generate_connection_request`, `generate_personalized_networking_message`, `prepare_followup_message` |
| Queue for manual sending | `queue_outreach`, `list_outreach_queue` |
| Your own data export | `import_linkedin_archive`, `list_inbox`, `get_conversation` |
| Searching your own data | `search_professionals`, `identify_relevant_connections`, `analyze_professional_profiles` |

`search_professionals` only searches your CRM and imported connections. It never invents people.

### Content — 14 tools (drafting and local storage)
`generate_linkedin_post`, `generate_carousel_content`, `generate_professional_article`, `generate_technical_post`, `generate_project_showcase`, `generate_career_update`, `generate_hashtags`, `generate_content_calendar`, `rewrite_post`, `analyze_post_quality`, `save_content_draft`, `save_content_calendar`, `list_content_drafts`, `verify_post_publication`.

### Discovery — 6 tools
`discover_public_web_leads`, `discover_recruiters`, `discover_companies`, `search_public_web` (Tavily/Brave when configured, DuckDuckGo HTML fallback otherwise), `save_discovered_professional` (dedupes by name + company), `list_source_records` (source evidence trail).

### Research — 5 tools
`research_company` (robots.txt-respecting), `analyze_company_culture`, `identify_recruitment_requirements`, `prepare_recruiter_outreach`, `generate_company_specific_application_strategy`.

### Analytics and monitoring — 11 tools
| Tool | Notes |
|---|---|
| `generate_weekly_report`, `generate_monthly_report`, `generate_career_report` | Built from your own database. |
| `health_report`, `capability_matrix`, `list_notifications`, `backup_database` | System health, honest capability status, notifications, SQLite backup. |
| `analyze_profile_metrics`, `analyze_post_performance`, `track_follower_growth`, `track_engagement` | Real LinkedIn numbers are `not_available_via_public_api` — never invented. |

### Automation and system — 13 tools
| Group | Tools |
|---|---|
| Routines | `schedule_routine`, `list_routines`, `run_due_routines`, `enable_routine`, `disable_routine`, `allowed_routines` |
| Orchestration | `plan_and_execute`, `list_workflows`, `get_workflow` |
| System | `oauth_authorize_url`, `oauth_exchange_code`, `oauth_token_status`, `server_info` |

Allowed routines: `daily_job_discovery`, `weekly_career_report`, `monthly_profile_audit`, `followup_reminder_check`, `health_check`. Restricted names such as `bulk_invite_contacts` are refused with `permission_required`.

`plan_and_execute` turns a natural-language goal into a plan, runs Level 1–2 steps itself, and stops Level 3–4 steps at the approval page.

### Local helpers — 9 tools
`find_company_contact` (shared addresses only, such as careers@/hr@), `list_upload_files`, and the browser tools `browser_open`, `browser_read`, `browser_click`, `browser_fill`, `browser_upload`, `browser_screenshot`, `browser_close` (limits below).

---

## 🔐 What needs your PIN first

There is deliberately **no approval tool**. You type the PIN at <http://127.0.0.1:8787/> (served by `python runner.py`). The page stores an Ed25519 signature made with a key encrypted under that PIN; the MCP server holds only the public key. Editing the content afterwards invalidates the approval and requires approval again.

| What | Tools |
|---|---|
| Publish a post | `request_post_publish_approval`, `publish_draft` |
| Schedule a post | `schedule_post`, `list_scheduled_posts`, `cancel_scheduled_post` |
| Edit a published post | `request_edit_post_approval`, `edit_post` |
| Comment or like | `comment_on_post`, `like_post` |
| Email with follow-ups | `send_outreach_email`, `list_outreach_emails`, `cancel_outreach_email`, `outreach_results`, `list_email_replies` |
| Inspect or stop anything | `list_pending_approvals`, `get_approval`, `reject_action`, `edit_approval_content`, `execute_approved_action`, `approval_policy` |

`execute_approved_action` does nothing without a valid signature. `reject_action` needs no PIN because it only stops things.

One approval covers an email **and** up to 3 follow-ups. Follow-ups stop when the person replies or the address bounces.

---

## 🖱️ What needs you to press the final button

- **Messages and connection requests:** `queue_outreach` puts the text on the local page. "Copy and open LinkedIn" copies it and opens the profile. You press Send, then "I sent it", which records it and sets a 7-day follow-up.
- **Job application forms:** the browser fills fields, picks dropdown options, ticks boxes and attaches your resume from `data/uploads`. You press Submit.
- **Profile edits:** the text is prepared for you to paste into LinkedIn.

---

## ❌ What it cannot do

### LinkedIn's rules
1. **No automatic DMs or invitations.** No public API exists; the server queues text for you to send.
2. **No live inbox, notifications or profile-viewer reading.** Only LinkedIn's notification emails (with a mailbox connected) or your own data export.
3. **No real analytics.** Impressions, follower counts, reach and profile views are not in the public API. Reported as `not_available_via_public_api`.
4. **No LinkedIn job search API.** `/v2/jobSearch` returns 404 for standard apps; public job boards are used instead.
5. **No scraping, CAPTCHA bypass, or cookie/token extraction.** Not implemented anywhere.
6. **No profile writes through the API.** Partner-only; text is prepared for you.
7. **No deleting or retracting a published post.** No such tool exists.
8. **No reading other people's profiles.** Only what you saved or imported.

### Approval and safety
9. **No AI approval.** The signing key lives only behind your PIN on the local page.
10. **No sending email without approval.** No guessing addresses either: they come from you or a company's own website.
11. **No attachments outside `data/uploads`.** Max 10 MB, and the file must be byte-identical to what you approved (SHA-256 checked before sending).
12. **No email beyond the limits:** 20 per 24 hours, at least 1 minute apart, at most 3 follow-ups, each 2–60 days after the previous one.

### Browser
13. **No LinkedIn, localhost, home-network IPs, `file:` or `javascript:` URLs.**
14. **No typing passwords, OTPs or card numbers.**
15. **No pressing Submit, Send, Pay, Delete, Accept, Sign in or similar final buttons.**

### Mailbox
16. **No reading anything except LinkedIn notifications and replies to your outreach.** LinkedIn security emails are skipped; unverified senders are ignored; nothing is marked read, moved or deleted.

### Reliability and honesty
17. **No LinkedIn publishing without `w_member_social`.** Returns `permission_required`.
18. **No guarantee for comments and likes.** Some LinkedIn apps are refused; the page says so and nothing is posted.
19. **No always-on execution.** Nothing runs while your computer is off. A scheduled post more than `SCHEDULED_POST_MAX_DELAY_MINUTES` (120) late is marked `missed`, not published.
20. **No resume parsing.** Files are attached and uploaded, not analysed.
21. **No invented data.** Unreachable sources produce an empty list plus an `error`, never fake jobs, people or scores.
22. **No retry of uncertain actions.** A timed-out publish becomes `unknown` and is never repeated, so you never get a double post.
23. **No protection against a program with write access to this folder.** The PIN stops misuse of *this server's tools* only.

---

## ⚙️ What must be set up first

| Need | Why | How |
|---|---|---|
| LinkedIn OAuth app | almost all LinkedIn reads and writes | `LINKEDIN_CLIENT_ID` / `LINKEDIN_CLIENT_SECRET` in `.env`, then `oauth_authorize_url` → `oauth_exchange_code` |
| `w_member_social` scope | publish, edit, comment, like | LinkedIn app → Share on LinkedIn product (needs approval from LinkedIn) |
| Approval PIN | anything external | `python runner.py set-pin` |
| Runner | scheduling and email without Claude open | `python runner.py install` (or `python runner.py run`) |
| Mailbox app password | email outreach and LinkedIn activity | `python runner.py connect-email` (Gmail app password; Outlook/Hotmail do not support app passwords) |
| Chrome or Edge | browser tools | install a browser, or `python -m playwright install chromium` |
| Ollama or OpenAI key | better AI text | optional; a deterministic stub is used otherwise |
| Tavily or Brave key | stronger web discovery | optional; DuckDuckGo fallback otherwise |

---

## ⚠️ Data caveats

- **LinkedIn archive import:** the export is a snapshot from the day you requested it. Exports made since 20 December 2026 no longer include company, position or email address, so a missing company never erases a company already stored.
- **LinkedIn notification emails:** message text is often cut short. The server knows only what LinkedIn emails you; turn those emails on under LinkedIn → Settings → Notifications.
- **Local analytics:** reports only count what is in the SQLite database (discovered jobs, applications, contacts, emails, approvals). They are not LinkedIn's numbers.
