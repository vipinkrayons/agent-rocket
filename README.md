# Dispatch — Outreach Agent (Web UI)

A local web app that wraps the job/freelance outreach agent in a browser UI.
Runs entirely on your machine — the only network calls are to Qwen
(DashScope) for generating each email, and Gmail SMTP for sending.

## Setup

```bash
pip install flask pandas openpyxl openai pypdf python-docx --break-system-packages
python3 server.py
```

Then open **http://127.0.0.1:5050** in your browser.

## Using it

1. **Résumé** — upload your .pdf or .docx resume.
2. **Target companies** — upload an .xlsx with columns: Company Name, Email,
   Contact Name, Country, Role/Focus, Details (a sample file,
   `target_companies.xlsx`, is included).
3. **Credentials** — enter your DashScope API key, Gmail address, and Gmail
   app password directly in the browser. These are held in memory for the
   browser tab only — never written to disk, never sent anywhere except to
   Qwen and Gmail when you actually generate or send.
4. Click **Open manifest** to see your companies listed as a ledger.
5. Click any row to open it, then **Draft this pitch** to generate the
   email, review/edit it, and **Send this pitch** when ready — or use
   **Draft all pending** to generate every email in one pass, then send
   them one by one after reviewing each.

Every send is logged locally to `output/send_log.csv` so re-uploading the
same target list later won't double-email anyone (already-sent rows show
as "Already sent").

## Notes

- Getting a DashScope key: https://bailian.console.aliyun.com — activate
  Model Studio, then create an API key.
- Getting a Gmail app password: https://myaccount.google.com/apppasswords
  (requires 2-Step Verification turned on).
- If DashScope calls fail with an auth/connection error, check the
  "Account region" dropdown — international vs. China accounts use
  different endpoints.
