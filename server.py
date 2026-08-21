"""
Dispatch — local web server for the AI outreach agent.
=========================================================
Runs a small Flask backend on your own machine that the HTML/CSS/JS
frontend talks to. Nothing leaves your computer except the two calls
you're already making from the command-line version: one to Qwen
(DashScope) to generate each email, and one to Gmail's SMTP server to
send it.

SETUP
-----
pip install flask pandas openpyxl openai pypdf python-docx --break-system-packages
python3 server.py

Then open http://127.0.0.1:5050 in your browser.

Your DASHSCOPE_API_KEY, GMAIL_ADDRESS, and GMAIL_APP_PASSWORD are entered
in the browser UI itself (Settings panel) rather than as environment
variables, so there's nothing to export beforehand — just run the server.
Credentials are held in memory for the running session only; they are
never written to disk and are lost when you stop the server.
"""

import csv
import os
import smtplib
import uuid
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

import pandas as pd
from flask import Flask, jsonify, request, send_from_directory
from openai import OpenAI

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"
OUTPUT_DIR = BASE_DIR / "output"
LOG_FILE = OUTPUT_DIR / "send_log.csv"
UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

app = Flask(__name__, static_folder="static", static_url_path="/static")

# In-memory session state (single user, local tool — simple is fine)
STATE = {
    "resume_text": "",
    "resume_filename": "",
    "companies": [],  # list of dicts
}

QWEN_BASE_URLS = {
    "international": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
    "china": "https://dashscope.aliyuncs.com/compatible-mode/v1",
}


# ---------------------------------------------------------------------------
# Resume extraction (same logic as job_agent.py)
# ---------------------------------------------------------------------------

def extract_resume_text(path: Path) -> str:
    if path.suffix.lower() == ".docx":
        from docx import Document
        doc = Document(str(path))
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    if cell.text.strip():
                        parts.append(cell.text.strip())
        return "\n".join(parts)
    elif path.suffix.lower() == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        return "\n".join(page.extract_text() or "" for page in reader.pages).strip()
    else:
        raise ValueError(f"Unsupported resume format: {path.suffix}")


def load_companies_df(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path)
    col_map = {}
    for col in df.columns:
        key = col.strip().lower()
        if "company" in key:
            col_map[col] = "company_name"
        elif "contact" in key or key == "name":
            col_map[col] = "contact_name"
        elif "mail" in key:
            col_map[col] = "email"
        elif "country" in key or "location" in key:
            col_map[col] = "country"
        elif "role" in key or "focus" in key or "position" in key:
            col_map[col] = "role_focus"
        elif "detail" in key or "note" in key or "context" in key:
            col_map[col] = "details"
    df = df.rename(columns=col_map)

    required = {"company_name", "email"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing required column(s): {missing}. Found: {list(df.columns)}")

    for optional_col in ["contact_name", "country", "role_focus", "details"]:
        if optional_col not in df.columns:
            df[optional_col] = ""

    df = df.dropna(subset=["email"])
    df["email"] = df["email"].astype(str).str.strip()
    return df.fillna("")


SYSTEM_PROMPT = """You are helping {sender_name} write short, sharp outreach emails to \
apply for jobs or pitch freelance/contract work at specific companies, based on their resume.

You will be given:
- The sender's resume/CV text (their real skills, experience, achievements)
- Details about ONE target company (what role/opportunity exists there, and context \
about their situation, e.g. an open job posting, or a specific pain point they mentioned publicly)

Your job:
1. Identify 1-3 specific, real things from the resume that are most relevant to THIS \
company's situation. Do not invent experience that isn't in the resume.
2. Write a short outreach email (120-170 words) that:
   - Opens by referencing something SPECIFIC about the company's situation (the role, \
the pain point, the context given) — not a generic opener.
   - Connects 1-2 concrete pieces of the sender's real background to that specific situation.
   - If it's a job posting: frame it as applying / expressing strong interest.
   - If it's a freelance/contract opportunity: frame it as offering to help on a \
project or trial basis.
   - Ends with a clear, low-friction next step.
   - Confident but not desperate. No generic filler phrases.
3. Sign off with the sender's name, and on following lines any of: phone, LinkedIn, \
portfolio — only include ones that were actually provided to you.

Output ONLY the email body (greeting through sign-off). No subject line label inside \
the body, no preamble, no markdown formatting, no explanation of your reasoning.

Also separately provide a short, specific subject line (under 10 words, no clickbait, \
no emojis, references the role or opportunity) on the very first line, followed by a \
line that just says '---', followed by the email body."""


def generate_email(client, resume_text, company, sender):
    contact_line = company.get("contact_name") or "Hiring Manager"
    user_prompt = f"""RESUME/CV TEXT:
{resume_text}

---

TARGET COMPANY:
Company Name: {company['company_name']}
Contact Name: {contact_line}
Country: {company.get('country') or 'Not specified'}
Role/Opportunity: {company.get('role_focus') or 'Not specified'}
Details/Context: {company.get('details') or 'No additional context provided.'}

Write the subject line and email as instructed."""

    signoff_extras = []
    if sender.get("phone"):
        signoff_extras.append(f"Phone: {sender['phone']}")
    if sender.get("linkedin"):
        signoff_extras.append(f"LinkedIn: {sender['linkedin']}")
    if sender.get("portfolio"):
        signoff_extras.append(f"Portfolio: {sender['portfolio']}")

    system = SYSTEM_PROMPT.format(sender_name=sender.get("name", "the applicant"))
    if signoff_extras:
        system += "\n\nInclude these in the sign-off (only these, nothing invented):\n" + "\n".join(signoff_extras)

    response = client.chat.completions.create(
        model=sender.get("model", "qwen-max"),
        max_tokens=700,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user_prompt},
        ],
    )
    raw = response.choices[0].message.content.strip()

    if "---" in raw:
        subject, body = raw.split("---", 1)
        subject, body = subject.strip(), body.strip()
    else:
        subject = f"Interest in opportunities at {company['company_name']}"
        body = raw
    return subject, body


def send_email_gmail(gmail_address, gmail_app_password, sender_name, to_email, subject, body):
    msg = MIMEMultipart()
    msg["From"] = f"{sender_name} <{gmail_address}>"
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))
    with smtplib.SMTP("smtp.gmail.com", 587) as server:
        server.starttls()
        server.login(gmail_address, gmail_app_password)
        server.send_message(msg)


def log_send(company_name, email, subject, status):
    is_new = not LOG_FILE.exists()
    with open(LOG_FILE, "a", newline="") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow(["timestamp", "company_name", "email", "subject", "status"])
        writer.writerow([datetime.now().isoformat(timespec="seconds"), company_name, email, subject, status])


def already_sent_emails():
    if not LOG_FILE.exists():
        return set()
    df = pd.read_csv(LOG_FILE)
    sent = df[df["status"] == "sent"]
    return set(sent["email"].astype(str).str.strip().str.lower())


# ---------------------------------------------------------------------------
# Routes — serve the frontend
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return send_from_directory(BASE_DIR / "templates", "index.html")


# ---------------------------------------------------------------------------
# API — upload resume
# ---------------------------------------------------------------------------

@app.route("/api/upload-resume", methods=["POST"])
def upload_resume():
    file = request.files.get("resume")
    if not file:
        return jsonify({"error": "No file uploaded"}), 400
    ext = Path(file.filename).suffix.lower()
    if ext not in (".pdf", ".docx"):
        return jsonify({"error": "Resume must be a .pdf or .docx file"}), 400

    save_path = UPLOAD_DIR / f"resume{ext}"
    file.save(save_path)
    try:
        text = extract_resume_text(save_path)
    except Exception as e:
        return jsonify({"error": f"Could not read resume: {e}"}), 400

    if len(text.strip()) < 50:
        return jsonify({"error": "Very little text could be extracted. Is this a scanned/image PDF?"}), 400

    STATE["resume_text"] = text
    STATE["resume_filename"] = file.filename
    return jsonify({"filename": file.filename, "char_count": len(text), "preview": text[:400]})


# ---------------------------------------------------------------------------
# API — upload target companies excel
# ---------------------------------------------------------------------------

@app.route("/api/upload-companies", methods=["POST"])
def upload_companies():
    file = request.files.get("companies")
    if not file:
        return jsonify({"error": "No file uploaded"}), 400
    save_path = UPLOAD_DIR / "targets.xlsx"
    file.save(save_path)
    try:
        df = load_companies_df(save_path)
    except Exception as e:
        return jsonify({"error": str(e)}), 400

    records = df.to_dict(orient="records")
    for i, r in enumerate(records):
        r["_row_id"] = i
        r["status"] = "pending"
        r["subject"] = ""
        r["body"] = ""
    STATE["companies"] = records
    already = already_sent_emails()
    for r in records:
        if r["email"].strip().lower() in already:
            r["status"] = "already_sent"

    return jsonify({"count": len(records), "companies": records})


# ---------------------------------------------------------------------------
# API — generate one email preview
# ---------------------------------------------------------------------------

@app.route("/api/generate/<int:row_id>", methods=["POST"])
def generate_one(row_id):
    payload = request.get_json(force=True)
    dashscope_key = payload.get("dashscope_key", "").strip()
    region = payload.get("region", "international")
    sender = payload.get("sender", {})

    if not dashscope_key:
        return jsonify({"error": "DashScope API key is required"}), 400
    if not STATE["resume_text"]:
        return jsonify({"error": "Upload a resume first"}), 400

    company = next((c for c in STATE["companies"] if c["_row_id"] == row_id), None)
    if not company:
        return jsonify({"error": "Company row not found. Re-upload the sheet."}), 404

    client = OpenAI(api_key=dashscope_key, base_url=QWEN_BASE_URLS.get(region, QWEN_BASE_URLS["international"]))
    try:
        subject, body = generate_email(client, STATE["resume_text"], company, sender)
    except Exception as e:
        return jsonify({"error": f"Generation failed: {e}"}), 500

    company["subject"] = subject
    company["body"] = body
    company["status"] = "drafted"

    out_path = OUTPUT_DIR / f"{row_id:03d}_{''.join(c if c.isalnum() else '_' for c in company['company_name'])[:50]}.txt"
    out_path.write_text(f"To: {company['email']}\nSubject: {subject}\n\n{body}\n")

    return jsonify({"row_id": row_id, "subject": subject, "body": body, "status": "drafted"})


# ---------------------------------------------------------------------------
# API — edit a drafted email (user can tweak before sending)
# ---------------------------------------------------------------------------

@app.route("/api/update/<int:row_id>", methods=["POST"])
def update_one(row_id):
    payload = request.get_json(force=True)
    company = next((c for c in STATE["companies"] if c["_row_id"] == row_id), None)
    if not company:
        return jsonify({"error": "Row not found"}), 404
    company["subject"] = payload.get("subject", company["subject"])
    company["body"] = payload.get("body", company["body"])
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# API — send one email
# ---------------------------------------------------------------------------

@app.route("/api/send/<int:row_id>", methods=["POST"])
def send_one(row_id):
    payload = request.get_json(force=True)
    gmail_address = payload.get("gmail_address", "").strip()
    gmail_app_password = payload.get("gmail_app_password", "").strip()
    sender_name = payload.get("sender_name", "").strip() or gmail_address

    if not gmail_address or not gmail_app_password:
        return jsonify({"error": "Gmail address and app password are required"}), 400

    company = next((c for c in STATE["companies"] if c["_row_id"] == row_id), None)
    if not company:
        return jsonify({"error": "Row not found"}), 404
    if not company.get("subject") or not company.get("body"):
        return jsonify({"error": "Generate the email before sending"}), 400

    try:
        send_email_gmail(gmail_address, gmail_app_password, sender_name,
                          company["email"], company["subject"], company["body"])
        company["status"] = "sent"
        log_send(company["company_name"], company["email"], company["subject"], "sent")
        return jsonify({"row_id": row_id, "status": "sent"})
    except Exception as e:
        company["status"] = "send_failed"
        log_send(company["company_name"], company["email"], company["subject"], f"send_failed: {e}")
        return jsonify({"error": str(e)}), 500


# ---------------------------------------------------------------------------
# API — current state (for refresh)
# ---------------------------------------------------------------------------

@app.route("/api/state", methods=["GET"])
def get_state():
    return jsonify({
        "resume_filename": STATE["resume_filename"],
        "companies": STATE["companies"],
    })


if __name__ == "__main__":
    print("\n  Dispatch is running -> open http://127.0.0.1:5050 in your browser\n")
    app.run(host="127.0.0.1", port=5050, debug=False)
