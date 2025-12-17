import argparse
import csv
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from email.utils import parseaddr
from typing import List, Optional

import dns.exception
import dns.resolver
import smtplib
import socket


EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass
class ValidationResult:
    email: str
    syntax_valid: bool
    has_mx_record: bool
    smtp_checked: bool
    smtp_status: str
    smtp_code: Optional[int]
    smtp_message: str
    overall_status: str


def is_valid_syntax(email: str) -> bool:
    name, addr = parseaddr(email)
    if not addr or "@" not in addr:
        return False
    if not EMAIL_REGEX.match(addr):
        return False
    return True


def lookup_mx_records(domain: str, timeout: int) -> List[str]:
    resolver = dns.resolver.Resolver()
    resolver.lifetime = timeout
    resolver.timeout = timeout

    try:
        answers = resolver.resolve(domain, "MX")
    except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.exception.Timeout, dns.resolver.NoNameservers, dns.resolver.YXDOMAIN):
        return []
    records = []
    for rdata in answers:
        # rdata.exchange is a dns.name.Name
        records.append(str(rdata.exchange).rstrip("."))
    return records


def check_smtp(email: str, mx_hosts: List[str], timeout: int) -> ValidationResult:
    local_email = email
    for mx in mx_hosts:
        try:
            with smtplib.SMTP(host=mx, port=25, timeout=timeout) as server:
                server.ehlo_or_helo_if_needed()
                # Use a neutral MAIL FROM, not your real sender
                code, _ = server.mail("validator@example.com")
                if code < 200 or code >= 300:
                    continue
                code, msg = server.rcpt(local_email)
                message = msg.decode(errors="ignore") if isinstance(msg, bytes) else str(msg)

                if 200 <= code < 300:
                    return ValidationResult(
                        email=local_email,
                        syntax_valid=True,
                        has_mx_record=True,
                        smtp_checked=True,
                        smtp_status="valid",
                        smtp_code=code,
                        smtp_message=message,
                        overall_status="valid",
                    )
                if 500 <= code < 600:
                    return ValidationResult(
                        email=local_email,
                        syntax_valid=True,
                        has_mx_record=True,
                        smtp_checked=True,
                        smtp_status="invalid",
                        smtp_code=code,
                        smtp_message=message,
                        overall_status="invalid_smtp",
                    )
        except (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected, smtplib.SMTPHeloError, smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError, socket.timeout, OSError) as exc:
            last_error = str(exc)
            continue

    return ValidationResult(
        email=local_email,
        syntax_valid=True,
        has_mx_record=True,
        smtp_checked=True,
        smtp_status="unknown",
        smtp_code=None,
        smtp_message="All MX hosts failed or returned ambiguous responses",
        overall_status="unknown",
    )


def validate_email_address(email: str, enable_smtp: bool, timeout: int) -> ValidationResult:
    clean_email = email.strip().lower()
    if not clean_email:
        return ValidationResult(
            email=clean_email,
            syntax_valid=False,
            has_mx_record=False,
            smtp_checked=False,
            smtp_status="invalid",
            smtp_code=None,
            smtp_message="Empty email",
            overall_status="invalid_syntax",
        )

    if not is_valid_syntax(clean_email):
        return ValidationResult(
            email=clean_email,
            syntax_valid=False,
            has_mx_record=False,
            smtp_checked=False,
            smtp_status="invalid",
            smtp_code=None,
            smtp_message="Invalid syntax",
            overall_status="invalid_syntax",
        )

    domain = clean_email.split("@", 1)[1]
    mx_records = lookup_mx_records(domain, timeout=timeout)
    if not mx_records:
        return ValidationResult(
            email=clean_email,
            syntax_valid=True,
            has_mx_record=False,
            smtp_checked=False,
            smtp_status="unknown",
            smtp_code=None,
            smtp_message="No MX records found",
            overall_status="no_mx",
        )

    if not enable_smtp:
        return ValidationResult(
            email=clean_email,
            syntax_valid=True,
            has_mx_record=True,
            smtp_checked=False,
            smtp_status="skipped",
            smtp_code=None,
            smtp_message="SMTP check disabled",
            overall_status="valid_dns_only",
        )

    return check_smtp(clean_email, mx_records, timeout=timeout)


def load_emails_from_csv(path: str) -> List[str]:
    emails: List[str] = []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        # Be tolerant: if header names are odd, just use the first column as email
        if not reader.fieldnames:
            raise ValueError("CSV appears to have no header row or columns")
        email_key = reader.fieldnames[0]
        for row in reader:
            value = (row.get(email_key) or "").strip()
            if value:
                emails.append(value)
    # Deduplicate while preserving order
    seen = set()
    unique: List[str] = []
    for e in emails:
        if e not in seen:
            seen.add(e)
            unique.append(e)
    return unique


def write_results_to_csv(path: str, results: List[ValidationResult]) -> None:
    fieldnames = [
        "email",
        "syntax_valid",
        "has_mx_record",
        "smtp_checked",
        "smtp_status",
        "smtp_code",
        "smtp_message",
        "overall_status",
    ]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            writer.writerow(
                {
                    "email": r.email,
                    "syntax_valid": r.syntax_valid,
                    "has_mx_record": r.has_mx_record,
                    "smtp_checked": r.smtp_checked,
                    "smtp_status": r.smtp_status,
                    "smtp_code": r.smtp_code if r.smtp_code is not None else "",
                    "smtp_message": r.smtp_message,
                    "overall_status": r.overall_status,
                }
            )


def process_emails_in_bulk(
    input_path: str,
    output_path: str,
    enable_smtp: bool,
    max_workers: int,
    timeout: int,
) -> None:
    emails = load_emails_from_csv(input_path)
    total = len(emails)
    print(f"Loaded {total} unique emails from {input_path}")

    results: List[ValidationResult] = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_email = {
            executor.submit(validate_email_address, email, enable_smtp, timeout): email
            for email in emails
        }
        completed = 0
        try:
            for future in as_completed(future_to_email):
                result = future.result()
                results.append(result)
                completed += 1
                if completed % 50 == 0 or completed == total:
                    print(f"Processed {completed}/{total} emails")
        except KeyboardInterrupt:
            print("Interrupted by user, writing partial results...")

    write_results_to_csv(output_path, results)
    print(f"Wrote {len(results)} results to {output_path}")

    summary = {}
    for r in results:
        summary[r.overall_status] = summary.get(r.overall_status, 0) + 1
    print("Summary by overall_status:")
    for status, count in summary.items():
        print(f"  {status}: {count}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Bulk email validator. Reads a CSV with an 'email' column and writes"
            " a CSV with validation results."
        )
    )
    parser.add_argument(
        "-i",
        "--input",
        required=True,
        help='Path to input CSV file (must contain an "email" column)',
    )
    parser.add_argument(
        "-o",
        "--output",
        required=True,
        help="Path to output CSV file where results will be written",
    )
    parser.add_argument(
        "--enable-smtp",
        action="store_true",
        help=(
            "Enable SMTP-level verification (may be slow or blocked on some networks)."
            " If not set, only syntax and DNS/MX checks are performed."
        ),
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=10,
        help="Maximum number of worker threads (default: 10)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=10,
        help="Timeout in seconds for DNS and SMTP operations (default: 10)",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    process_emails_in_bulk(
        input_path=args.input,
        output_path=args.output,
        enable_smtp=args.enable_smtp,
        max_workers=args.workers,
        timeout=args.timeout,
    )


if __name__ == "__main__":
    main()


