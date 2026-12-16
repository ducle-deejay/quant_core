from __future__ import annotations

import argparse
import functools
import logging
import os
import plistlib
import subprocess
import sys
from datetime import UTC
from datetime import date
from datetime import datetime
from datetime import time
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

from market_data import LOCAL_TIMEZONE
from market_data.daily import EMPTY_INLINE_FIELD
from market_data.daily import RunAttempt
from market_data.daily import alert_failed
from market_data.daily import run_attempt
from market_data.daily import run_fields
from market_data.logs import configure as configure_logging
from market_data.logs import fields
from market_data.notify import ALERTED_EXIT_CODE
from market_data.notify import GREEN
from market_data.notify import RED
from market_data.notify import YELLOW
from market_data.notify import Alert
from market_data.notify import DiscordWebhook
from market_data.notify import code_block
from market_data.notify import send_alert
from market_data.sources.binance.extract import BARS
from market_data.sources.binance.pipeline import RunReport
from market_data.sources.binance.pipeline import ingest


ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
DATA_ROOT = Path(os.environ["DATA_ROOT"])
CATALOG_PATH = DATA_ROOT / "catalog_crypto"
RAW_ROOT = DATA_ROOT / "raw" / "crypto" / "binance"
LOG_DIR = DATA_ROOT / "logs"
LAUNCHD_LOG_DIR = LOG_DIR / "launchd"
JOB = "crypto_ingest"
LABEL = "io.quant-core.daily-crypto-ingest"
RUN_AT = time(22, 0)
SYMBOLS = ["ETHUSDT", "SOLUSDT", "XRPUSDT"]
CATCH_UP_DAYS = 7
WORKERS = 8
logger = logging.getLogger("CryptoPipeline")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("ingest", "schedule"))
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    parser.add_argument("--workers", type=int, default=WORKERS)
    args = parser.parse_args()
    if args.command == "schedule":
        schedule()
        return
    attempt = run_attempt(None if args.start or args.end else datetime.now(LOCAL_TIMEZONE), (RUN_AT,))
    today = datetime.now(UTC).date()
    end = args.end or today - timedelta(days=1)
    start = args.start or end - timedelta(days=CATCH_UP_DAYS - 1)
    log_path = configure_logging(LOG_DIR, JOB, today)
    webhook_url = os.getenv("DATA_DISCORD_WEBHOOK_URL", "").strip()
    notifier = DiscordWebhook(webhook_url) if webhook_url else None
    logger.info("run started %s", fields(symbols=",".join(SYMBOLS), start=start, end=end, workers=args.workers))
    started = datetime.now(LOCAL_TIMEZONE)
    try:
        report = ingest(
            symbols=SYMBOLS,
            catalog_path=CATALOG_PATH,
            raw_root=RAW_ROOT,
            start=start,
            end=end,
            workers=args.workers,
            worker_setup=functools.partial(configure_logging, LOG_DIR, JOB, today),
        )
    except Exception as error:
        logger.exception("run failed %s", fields(error=f"{type(error).__name__}: {error}"))
        run = run_fields(started, datetime.now(LOCAL_TIMEZONE))
        send_alert(notifier, alert_failed("Crypto data pipeline", error, attempt, str(log_path), run))
        sys.exit(ALERTED_EXIT_CODE)
    logger.info(
        "run finished %s",
        fields(ingested=len(report.ingested), not_published=len(report.not_published), failed=len(report.failed)),
    )
    if report.ingested or report.failed or report.not_published:
        run = run_fields(started, datetime.now(LOCAL_TIMEZONE))
        send_alert(notifier, alert_ingested(report, start, end, run, attempt, log_path))
    sys.exit(ALERTED_EXIT_CODE if report.failed else 0)


def schedule() -> None:
    path = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
    payload = {
        "Label": LABEL,
        "ProgramArguments": [
            "/bin/sh",
            str(Path(__file__).resolve().with_name("alert_on_crash.sh")),
            str(ALERTED_EXIT_CODE),
            str(LAUNCHD_LOG_DIR / f"{JOB}.err.log"),
            sys.executable,
            str(Path(__file__).resolve()),
            "ingest",
        ],
        "StartCalendarInterval": [{"Hour": RUN_AT.hour, "Minute": RUN_AT.minute}],
        "WorkingDirectory": str(ROOT),
        "StandardOutPath": str(LAUNCHD_LOG_DIR / f"{JOB}.out.log"),
        "StandardErrorPath": str(LAUNCHD_LOG_DIR / f"{JOB}.err.log"),
        "EnvironmentVariables": {
            "PATH": "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin",
            "PYTHONUNBUFFERED": "1",
        },
        "ProcessType": "Standard",
        "Umask": 0o027,
    }
    LAUNCHD_LOG_DIR.mkdir(parents=True, exist_ok=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(plistlib.dumps(payload))
    subprocess.run(["launchctl", "unload", str(path)], check=False, capture_output=True)
    subprocess.run(["launchctl", "load", str(path)], check=True)
    print(f"installed {path}")


def alert_ingested(
    report: RunReport,
    start: date,
    end: date,
    run: tuple[tuple[str, str, bool], ...],
    attempt: RunAttempt,
    log_path: Path,
) -> Alert:
    days = str(start) if start == end else f"{start} → {end}"
    differs = [f"{result.task}: {result.difference}" for result in report.ingested if result.difference]
    repeated = [f"{result.task}: {result.repeated_ids}" for result in report.ingested if result.repeated_ids]
    lines = {
        "Failed": [f"{result.task}: {result.error}" for result in report.failed],
        "Differs from Binance daily bar": differs,
        "Repeated trade ids dropped": repeated,
        "Not published": [str(task) for task in report.not_published],
    }
    warnings = [
        text
        for text, present in (
            ("trades differ from Binance daily bar", differs),
            ("days not published", report.not_published),
        )
        if present
    ]
    notes = warnings or (["repeated trade ids dropped"] if repeated else [])
    if report.failed:
        outlook = "manual run" if attempt.label == "manual" else "no retry left"
        summary, color = f"❌ Crypto data {days} failed — {outlook}", RED
    else:
        summary = f"{'⚠️' if warnings else '✅'} Crypto data {days} ingested" + (f" — {', '.join(notes)}" if notes else "")
        color = YELLOW if warnings else GREEN
    details = [(f"{title} ({len(items)})", code_block("\n".join(sorted(items))), False) for title, items in lines.items() if items]
    if details:
        details.append(("Log", f"`{log_path}`", False))
    return Alert(
        summary=summary,
        color=color,
        fields=(
            ("Days", days, True),
            ("Attempt", attempt.label, True),
            EMPTY_INLINE_FIELD,
            *run,
            ("Bars", f"{sum(result.rows for result in report.ingested if result.task.dataset == BARS):,}", True),
            ("Trades", f"{sum(result.rows for result in report.ingested if result.task.dataset != BARS):,}", True),
            EMPTY_INLINE_FIELD,
            *details,
        ),
    )


if __name__ == "__main__":
    main()
