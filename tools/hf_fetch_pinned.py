#!/usr/bin/env python3
"""Fetch only the files that match allow-patterns from a pinned Hugging Face revision, after tools/hf_preflight.py has approved the plan (size, disk, budget).

    python tools/hf_fetch_pinned.py --repo Qwen/Qwen4-35B-A3B --revision <40 hex> --pattern config.json --pattern 'tokenizer-compat/*' --out DIR --max-bytes 50000000

Exit codes: 0 done, 2 the plan was refused (size, disk, budget, revision), 3 a checksum differs (a PRODUCT problem: the file is not the pinned one), 4 the provider did not deliver after the permitted retries
(an INFRASTRUCTURE problem: rate limit 429, 5xx, timeout; the log line says `infra`). A rate limit is answered as the provider documents it (https://huggingface.co/docs/hub/en/rate-limits): wait for
`Retry-After` or the `t=` of the `RateLimit` header, at most 300 s per wait, five attempts. Nothing here gets around a limit: no second account, no other address.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import hf_preflight


MAX_ATTEMPTS = 5
MAX_WAIT = 300.0


def wait_seconds(err: urllib.error.HTTPError | None, attempt: int) -> float:
    """How long to wait before the next attempt: what the provider says (Retry-After seconds, or `t=` of the RateLimit header) else 5 s doubled per attempt; never more than MAX_WAIT."""
    headers = getattr(err, "headers", None)
    if headers is not None:
        ra = headers.get("Retry-After")
        if ra and ra.strip().isdigit():
            return min(float(ra), MAX_WAIT)
        m = re.search(r"\bt=(\d+)", headers.get("RateLimit") or "")
        if m:
            return min(float(m.group(1)), MAX_WAIT)
    return min(5.0 * 2 ** attempt, MAX_WAIT)


class InfraError(RuntimeError):
    """The provider did not deliver (rate limit, server error, network): an infrastructure failure, not a wrong file."""


def open_with_retry(url: str, timeout: float, *, opener=urllib.request.urlopen, sleep=time.sleep, log=lambda m: print(m, file=sys.stderr, flush=True)):
    last: Exception | None = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            return opener(url, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                raise  # 401, 403, 404: the request is wrong, waiting does not help
            last, wait = e, wait_seconds(e, attempt)
            log(json.dumps({"infra": f"http_{e.code}", "attempt": attempt + 1, "wait_s": wait}))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last, wait = e, wait_seconds(None, attempt)
            log(json.dumps({"infra": type(e).__name__, "attempt": attempt + 1, "wait_s": wait}))
        if attempt < MAX_ATTEMPTS - 1:
            sleep(wait)
    raise InfraError(f"{url}: {last}")


def download_file(url: str, dest: Path, expected_bytes: int | None = None, *, opener=urllib.request.urlopen, sleep=time.sleep, log=lambda m: print(m, file=sys.stderr, flush=True), counter: list | None = None) -> None:
    """One file, resumable inside the same job: a broken connection in the middle of the body (not only at the start) continues with a Range request from the bytes already on the disk, at most MAX_ATTEMPTS
    interruptions per file, each with the wait of the provider (wait_seconds). A server that answers 200 instead of 206 starts the file again. The size is compared with the published size when it is known.
    `counter` ([bytes]) is a running total of the received bytes for a progress line."""
    attempts = 0
    while True:
        have = dest.stat().st_size if dest.exists() else 0
        if expected_bytes is not None and have == expected_bytes:
            return
        if expected_bytes is not None and have > expected_bytes:
            dest.unlink()
            have = 0
        req = urllib.request.Request(url, headers={"Range": f"bytes={have}-"}) if have else url
        try:
            with open_with_retry(req, 120, opener=opener, sleep=sleep, log=log) as r:
                status = getattr(r, "status", None) or getattr(r, "code", 200)
                mode = "ab" if (have and status == 206) else "wb"
                with dest.open(mode) as o:
                    while chunk := r.read(1 << 22):
                        o.write(chunk)
                        if counter is not None:
                            counter[0] += len(chunk)
            if expected_bytes is None or dest.stat().st_size == expected_bytes:
                return
            raise http.client.IncompleteRead(b"", expected_bytes - dest.stat().st_size)
        except (http.client.IncompleteRead, ConnectionError, TimeoutError, urllib.error.URLError, OSError) as e:
            if isinstance(e, InfraError):
                raise
            attempts += 1
            if attempts >= MAX_ATTEMPTS:
                raise InfraError(f"{url}: Verbindung mehrfach unterbrochen: {type(e).__name__}")
            wait = wait_seconds(None, attempts)
            log(json.dumps({"infra": "resume", "after_bytes": dest.stat().st_size if dest.exists() else 0, "attempt": attempts, "wait_s": wait, "error": type(e).__name__}))
            sleep(wait)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 24):
            h.update(chunk)
    return h.hexdigest()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", required=True)
    p.add_argument("--revision", required=True)
    p.add_argument("--pattern", action="append", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--max-bytes", type=int, required=True)
    p.add_argument("--verify-sha", action="store_true", help="compare the SHA-256 of every LFS file with the one the Hugging Face API publishes")
    p.add_argument("--workers", type=int, default=2, help="parallel files; two are enough for the weight files of one model (measured: no gain beyond), a higher number only loads the runner")
    a = p.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    try:
        with open_with_retry(f"https://huggingface.co/api/models/{a.repo}/revision/{a.revision}?blobs=true", 60) as r:
            info = json.loads(r.read())
    except InfraError as e:
        print(json.dumps({"infra_failure": str(e)[:200]}))
        return 4
    plan = hf_preflight.plan_download(info["siblings"], a.pattern, revision=a.revision, free_disk=shutil.disk_usage(a.out).free, byte_budget=a.max_bytes)
    print(json.dumps({k: plan[k] for k in ("ok", "why", "bytes", "files")}))
    if not plan["ok"]:
        return 2
    lfs = {x["rfilename"]: (x.get("lfs") or {}).get("sha256") for x in info["siblings"]}
    sizes = {x["rfilename"]: x.get("size") for x in info["siblings"]}

    def one(f: str) -> str | None:
        dest = a.out / f
        dest.parent.mkdir(parents=True, exist_ok=True)
        if a.verify_sha and lfs.get(f) and dest.exists() and sha256_of(dest) == lfs[f]:
            return None  # an unchanged file that is already here (cache) is not downloaded again; the checksum was compared
        download_file(f"https://huggingface.co/{a.repo}/resolve/{a.revision}/{f}", dest, sizes.get(f))
        if a.verify_sha and lfs.get(f) and sha256_of(dest) != lfs[f]:
            return f
        return None

    try:
        with ThreadPoolExecutor(a.workers) as ex:
            bad = [f for f in ex.map(one, plan["files"]) if f]
    except InfraError as e:
        print(json.dumps({"infra_failure": str(e)[:200]}))
        return 4
    if bad:
        print(json.dumps({"sha_mismatch": bad}))
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
