## Bulk Email Validator (Local, Privacy‑First)

A simple, **local‑only** Python tool to bulk‑validate email addresses from a CSV file.

- **No 3rd‑party APIs**
- **No cloud services**
- **No telemetry**

Your email leads stay on **your machine**. The script only talks directly to the target domains’ **DNS** and (optionally) **SMTP** servers, which is unavoidable for real email verification.

---

### Features

- **Bulk CSV input / output**
  - Input: CSV with a list of emails.
  - Output: CSV with detailed validation results.
- **Local validation only**
  - No HTTP calls to any external verification API.
- **Validation checks**
  - **Syntax** (basic RFC‑style check).
  - **DNS / MX records** (does the domain accept mail?).
  - **Optional SMTP**:
    - Connects via SMTP to each domain’s MX host.
    - Performs `MAIL FROM` + `RCPT TO` to check mailbox existence.
- **Parallel processing**
  - Uses a thread pool to validate many emails concurrently.
- **Detailed results**
  - Status per email:
    - Syntax valid / invalid
    - MX present / missing
    - SMTP checked / skipped
    - SMTP code + message
    - Overall status (e.g. `valid`, `invalid_syntax`, `no_mx`, `valid_dns_only`, `invalid_smtp`, `unknown`)

---

### How It Works (High‑Level)

For each email:

1. **Syntax**  
   - Uses Python’s `email.utils.parseaddr` + a conservative regex.  
   - Quickly rejects obviously invalid formats.

2. **DNS / MX**  
   - Uses `dnspython` to query MX records for the domain.  
   - If no MX records: marks as `no_mx`.

3. **Optional SMTP (if enabled)**  
   - For each MX host:
     - Opens an SMTP connection to port `25`.
     - Sends `EHLO/HELO`.
     - Sends `MAIL FROM:<validator@example.com>`.
     - Sends `RCPT TO:<target@example.com>`.
   - Interprets the SMTP reply:
     - `2xx` → likely **valid**.
     - `5xx` → likely **invalid**.
     - Anything else / timeout → **unknown**.
   - Note: Many ISPs block outbound port 25, or servers may not support live verification; in such cases, SMTP results may be `unknown`.

---

### Requirements

- **Python**: 3.8+ (recommended)  
- **Dependencies**:
  - Listed in `requirements.txt`:

    ```text
    dnspython>=2.4.0,<3.0.0
    ```

- Internet access to:
  - Perform **DNS lookups**
  - Connect directly to each domain’s **MX** (SMTP) server (when SMTP is enabled).

---

### Installation

Clone the repo:

```bash
git clone <YOUR_REPO_URL> EmailVerifier
cd EmailVerifier
```

Create a virtual environment (optional but recommended):

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

---

### CSV Input Format

The tool expects a CSV file. It will treat the **first column** as the email column.

Minimal example: `emailsss.csv`:

```csv
email
john.doe@example.com
jane.smith@gmail.com
invalid-email
no-at-symbol.com
user@nonexistent-domain-xyz12345.com
support@yahoo.com
rrgoldmine@me.com
samerzzzz@gmail.com
riikshitishaanchand69@gmail.com
matt.robey@hotmail.co.uk
jimswiley@gmail.com
redwolftax@gmail.com
curtis.brian.2218@gmail.com
```

> You can add additional columns if you like; they’ll simply be ignored by the script.

---

### Usage

The main script is `bulk_email_validator.py`.

#### Basic (DNS / MX only, **no SMTP**)

```bash
python bulk_email_validator.py -i emailsss.csv -o validated_emails.csv
```

- Reads: `emailsss.csv`  
- Writes: `validated_emails.csv`  
- Checks: **syntax + DNS/MX**  
- Does **not** perform SMTP checks.

#### With SMTP verification (more accurate, but may be blocked)

```bash
python bulk_email_validator.py -i emailsss.csv -o validated_emails.csv --enable-smtp
```

- Adds a direct **SMTP `RCPT TO` check**.  
- If port 25 is blocked or the server doesn’t cooperate, many results will be `unknown`.

#### Tuning concurrency and timeouts

```bash
python bulk_email_validator.py \
  -i emailsss.csv \
  -o validated_emails.csv \
  --enable-smtp \
  --workers 20 \
  --timeout 15
```

- `--workers`: max number of concurrent threads (default: `10`).  
- `--timeout`: DNS/SMTP timeout in seconds (default: `10`).

---

### Output Format

The output CSV (e.g. `validated_emails.csv`) contains:

- `email`
- `syntax_valid` (True/False)
- `has_mx_record` (True/False)
- `smtp_checked` (True/False)
- `smtp_status`
  - `"valid"` / `"invalid"` / `"unknown"` / `"skipped"`
- `smtp_code`
  - Numeric SMTP code if available (e.g. `250`, `550`), otherwise empty.
- `smtp_message`
  - Raw SMTP reply text (when available).
- `overall_status`
  - `"invalid_syntax"` – bad format.  
  - `"no_mx"` – no MX records for domain.  
  - `"valid_dns_only"` – syntax + MX ok, SMTP disabled.  
  - `"valid"` – SMTP server accepted the RCPT.  
  - `"invalid_smtp"` – SMTP server returned a 5xx for RCPT.  
  - `"unknown"` – unable to determine, ambiguous or all attempts failed.

Example (simplified):

```csv
email,syntax_valid,has_mx_record,smtp_checked,smtp_status,smtp_code,smtp_message,overall_status
john.doe@example.com,True,True,True,valid,250,OK,valid
invalid-email,False,False,False,invalid,,Invalid syntax,invalid_syntax
user@nonexistent-domain-xyz12345.com,True,False,False,unknown,,No MX records found,no_mx
```

---

### Privacy & Security Notes

- **No email data is sent to any third‑party verification service.**
- All logic runs **locally**, and the script only connects to:
  - Public DNS resolvers (for MX).
  - Recipient domains’ **own** MX servers (for SMTP).
- You can:
  - Run this from behind a VPN if you prefer.
  - Inspect the code (`bulk_email_validator.py`) to verify behavior.

---

### Limitations

- SMTP verification is **best‑effort**:
  - Some providers (especially large ones like Gmail, Microsoft, etc.) don’t reliably reveal mailbox existence via `RCPT TO`.
  - Some servers are configured as **catch‑all**, or always return “OK” at RCPT stage.
- Port 25 may be blocked by:
  - Your ISP
  - Your hosting provider / VPS

Even with these limitations, combining syntax + MX + SMTP (when possible) provides a **much better signal** than syntax or MX alone.

---

### Roadmap / Ideas

- Optional:
  - Export to JSON as well as CSV.
  - Simple CLI filter flags (e.g. “only show valid emails”).
  - Reading email lists directly from a database instead of CSV.
- Contributions are welcome:
  - Bug fixes
  - Better SMTP heuristics
  - Experience reports on different ISPs / providers

---

### License

MIT (or your preferred license – update this section accordingly).

You are free to use, modify, and integrate this script into your own tools and workflows.


