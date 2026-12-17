#!/usr/bin/env python3
"""Review every packet in a session, one request per hand.

Two backends, same prompt, same validation, same manifest:

  claude-cli  (default)  spawn `claude -p` with --system-prompt/--tools "".
              Uses the CLI's own authenticated route but replaces the harness
              system prompt: one turn, no tools, no project files, no MCP.
  gateway                POST to $ANTHROPIC_BASE_URL/v1/messages with the
              key from $ANTHROPIC_CUSTOM_HEADERS. Cheapest per request; may
              be refused by a gateway policy that restricts model or route.

In both cases the reviewer sees exactly three things: review/PROMPT.md as the
system prompt, and review/tags.md plus one packet as the sole user message. It
cannot read another hand, a transcript, the results, or the web.

  # resumable: a valid reviews/hand_NNNN.md is a checkpoint
  .venv/bin/python -I tools/review_session.py --session sessions/<s>

Exit status: 0 all requested hands written and valid, 1 some hand failed after
retries, 2 configuration error.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib import error, request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_reviews import check_text  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PROMPT = ROOT / "review" / "PROMPT.md"
TAGS = ROOT / "review" / "tags.md"

RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504}


class ConfigError(Exception):
    pass


class AttemptError(Exception):
    def __init__(self, message, retryable=True, retry_after=None):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


# --------------------------------------------------------------------------- #
# backends
# --------------------------------------------------------------------------- #
def gateway_headers():
    headers = {
        "content-type": "application/json",
        "anthropic-version": "2023-06-01",
    }
    seen_key = False
    for line in os.environ.get("ANTHROPIC_CUSTOM_HEADERS", "").splitlines():
        if ":" not in line:
            continue
        name, value = line.split(":", 1)
        name, value = name.strip(), value.strip()
        if not name:
            continue
        headers[name] = value
        if name.lower() == "x-api-key":
            seen_key = True
    if not seen_key:
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise ConfigError(
                "no x-api-key in ANTHROPIC_CUSTOM_HEADERS and no ANTHROPIC_API_KEY",
            )
        headers["x-api-key"] = key
    return headers


def call_gateway(base_url, headers, body, timeout):
    url = base_url.rstrip("/") + "/v1/messages"
    req = request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read())
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        retry_after = exc.headers.get("retry-after")
        try:
            retry_after = float(retry_after) if retry_after else None
        except ValueError:
            retry_after = None
        raise AttemptError(
            f"HTTP {exc.code}: {detail}",
            retryable=exc.code in RETRY_STATUS,
            retry_after=retry_after,
        ) from exc
    except (error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise AttemptError(str(exc)) from exc


def response_text(payload):
    return "".join(
        block.get("text", "")
        for block in payload.get("content") or []
        if block.get("type") == "text"
    ).strip()


FENCE_RE = re.compile(r"^```[a-zA-Z]*\s*\n(.*?)\n```\s*$", re.S)


def clean_review(text):
    """Strip a code fence or preamble so validation sees the file itself."""
    text = text.strip()
    match = FENCE_RE.match(text)
    if match:
        text = match.group(1).strip()
    if not text.startswith("+++"):
        index = text.find("+++")
        if index != -1:
            text = text[index:]
    return text + "\n" if text else text


# --------------------------------------------------------------------------- #
# one hand
# --------------------------------------------------------------------------- #
class Context:
    def __init__(self, args, system, tags, out_dir, manifest_path):
        self.args = args
        self.backend = args.backend
        self.model = args.model
        self.system = system
        self.tags = tags
        self.out_dir = out_dir
        self.manifest_path = manifest_path
        self.lock = threading.Lock()
        self.results = {}
        self.workdir = None
        if self.backend == "gateway":
            self.headers = gateway_headers()
            self.base_url = os.environ.get("ANTHROPIC_BASE_URL")
            if not self.base_url:
                raise ConfigError(
                    "--backend gateway requires ANTHROPIC_BASE_URL",
                )
        else:
            # A neutral cwd: no project CLAUDE.md, settings or MCP servers.
            self.workdir = tempfile.mkdtemp(prefix="review_session_")

    def message(self, packet_text, previous=None, problems=None):
        text = (
            "Below are the tag vocabulary and the one packet to review.\n\n"
            f"{self.tags}\n\n---\n\n{packet_text}\n\n---\n\n"
            "Return the complete contents of the review file and nothing else: "
            "the +++ TOML front matter block, then the prose. Do not wrap it in "
            "code fences."
        )
        if previous is not None:
            text += (
                "\n\nYour previous attempt was rejected by the schema check.\n"
                f"Problems:\n- " + "\n- ".join(problems) +
                "\n\nPrevious attempt:\n" + previous[:4000] +
                "\n\nRewrite the whole file."
            )
        return text

    def generate(self, message):
        """Return the review text."""
        if self.backend == "gateway":
            body = {
                "model": self.model,
                "max_tokens": self.args.max_tokens,
                "system": self.system,
                "messages": [{"role": "user", "content": message}],
            }
            payload = call_gateway(
                self.base_url, self.headers, body, self.args.timeout,
            )
            if payload.get("stop_reason") == "max_tokens":
                raise AttemptError("output was truncated at max_tokens")
            return response_text(payload)

        command = [
            self.args.claude_bin, "-p", message,
            "--system-prompt", self.system,
            "--tools", "",
            "--output-format", "json",
            "--no-session-persistence",
            "--strict-mcp-config",
            "--disable-slash-commands",
        ]
        if self.model:
            command += ["--model", self.model]
        if self.args.effort:
            command += ["--effort", self.args.effort]
        # Bound a runaway hand: one review is ~2k output tokens, but a hard
        # five-decision hand can think for 95KB and take several minutes. Keep
        # the child to one turn; the wall clock is --timeout (default 900s).
        child_env = dict(os.environ)
        child_env["CLAUDE_CODE_MAX_TURNS"] = "1"
        try:
            proc = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,  # -p otherwise waits 3s for stdin
                capture_output=True,
                text=True,
                timeout=self.args.timeout,
                cwd=self.workdir,
                env=child_env,
            )
        except subprocess.TimeoutExpired as exc:
            raise AttemptError(f"claude -p timed out after {self.args.timeout}s") from exc
        except OSError as exc:
            raise AttemptError(f"cannot run {self.args.claude_bin}: {exc}",
                               retryable=False) from exc
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()[-500:]
            raise AttemptError(f"claude -p exited {proc.returncode}: {detail}")
        try:
            payload = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise AttemptError(f"unparseable claude -p output: {exc}") from exc
        if payload.get("is_error"):
            detail = (payload.get("result") or payload.get("subtype") or "")[:500]
            raise AttemptError(f"claude -p reported an error: {detail}")
        if payload.get("stop_reason") == "max_tokens":
            raise AttemptError("output was truncated at max_tokens")
        return payload.get("result") or ""

    def one(self, packet_path):
        hand = packet_path.stem
        packet_text = packet_path.read_text(encoding="utf-8")
        problems = None
        previous = None
        last_error = ""
        attempt_errors = []

        for attempt in range(1, self.args.retries + 2):
            message = self.message(packet_text, previous, problems)
            try:
                raw = self.generate(message)
            except AttemptError as exc:
                last_error = str(exc)
                attempt_errors.append(f"{attempt}: {last_error}")
                if not exc.retryable:
                    return self.finish(hand, "error", attempt, last_error,
                                       attempt_errors)
                wait = exc.retry_after or min(30.0, 2.0 ** attempt)
                time.sleep(wait + random.uniform(0, 0.5))
                continue

            text = clean_review(raw)
            problems = check_text(text)
            if not problems:
                write_atomic(self.out_dir / f"{hand}.md", text)
                return self.finish(hand, "ok", attempt, "")

            previous = text
            last_error = "; ".join(problems)
            attempt_errors.append(f"{attempt}: {last_error}")
            with self.lock:
                print(f"  retry {hand} attempt {attempt}: {last_error}",
                      flush=True)
            time.sleep(0.5 + random.uniform(0, 0.5))

        return self.finish(hand, "invalid", self.args.retries + 1,
                           last_error, attempt_errors)

    def finish(self, hand, status, attempts, error_text, attempt_errors=None):
        result = {
            "hand": hand,
            "status": status,
            "attempts": attempts,
        }
        if error_text:
            result["error"] = error_text
        if attempt_errors:
            result["attempt_errors"] = attempt_errors
        self.record(result)
        return result

    def record(self, result):
        with self.lock:
            self.results[result["hand"]] = result
            write_manifest(self.manifest_path, self.results)

    def close(self):
        if self.workdir:
            shutil.rmtree(self.workdir, ignore_errors=True)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def write_atomic(path, text):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_manifest(path, results):
    payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "hands": [results[k] for k in sorted(results)],
    }
    write_atomic(path, json.dumps(payload, indent=2) + "\n")


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main():
    parser = argparse.ArgumentParser(
        description="Review every packet, one request per hand.",
    )
    parser.add_argument("--session", required=True)
    parser.add_argument("--backend", choices=("claude-cli", "gateway"),
                        default="claude-cli")
    parser.add_argument("--claude-bin", default="claude")
    parser.add_argument("--concurrency", type=int, default=50,
                        help="concurrent reviewer processes")
    parser.add_argument("--model", default=os.environ.get(
        "CLAUDE_CODE_SUBAGENT_MODEL",
    ))
    parser.add_argument("--effort", choices=("low", "medium", "high", "xhigh",
                                             "max"), default=None)
    parser.add_argument("--max-tokens", type=int, default=8000)
    parser.add_argument("--timeout", type=float, default=900.0,
                        help="seconds per attempt (hard hands think for "
                             "several minutes)")
    parser.add_argument("--retries", type=int, default=3,
                        help="additional attempts after the first")
    parser.add_argument("--limit", type=int, default=0,
                        help="process at most N pending hands")
    parser.add_argument("--force", action="store_true",
                        help="re-review hands that already have a valid review")
    args = parser.parse_args()

    session = Path(args.session)
    packets_dir = session / "packets"
    reviews_dir = session / "reviews"
    if not packets_dir.is_dir():
        print(f"no packets under {packets_dir}", file=sys.stderr)
        return 2
    if not args.model:
        print("no --model and CLAUDE_CODE_SUBAGENT_MODEL is unset",
              file=sys.stderr)
        return 2

    packets = sorted(packets_dir.glob("*.md"))
    if not packets:
        print(f"no packets under {packets_dir}", file=sys.stderr)
        return 2

    pending = []
    for packet in packets:
        target = reviews_dir / packet.name
        if args.force or not target.exists() or check_text(
                target.read_text(encoding="utf-8")):
            pending.append(packet)
    if args.limit:
        pending = pending[:args.limit]

    system = PROMPT.read_text(encoding="utf-8")
    tags = TAGS.read_text(encoding="utf-8")

    targets = pending
    concurrency = args.concurrency
    out_dir = session / "reviews"
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = session / "review_session.json"

    if not targets:
        print("nothing to do")
        return 0

    ctx = Context(args, system, tags, out_dir, manifest)
    print(f"reviewing {len(targets)} hands -> {out_dir} "
          f"({args.backend}, concurrency {concurrency})")
    failed = []
    try:
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            futures = {pool.submit(ctx.one, p): p for p in targets}
            for future in as_completed(futures):
                packet = futures[future]
                try:
                    result = future.result()
                except Exception as exc:  # noqa: BLE001 - one hand must not stop the run
                    result = ctx.finish(
                        packet.stem, "error", 0,
                        f"{type(exc).__name__}: {exc}",
                    )
                if result["status"] != "ok":
                    failed.append(result)
                    print(f"FAIL {result['hand']} ({result['status']}): "
                          f"{result.get('error', '')}", flush=True)
                else:
                    print(f"ok   {result['hand']}", flush=True)
    except KeyboardInterrupt:
        print("\ninterrupted; manifest written", file=sys.stderr)
        return 130
    finally:
        ctx.close()

    done = [r for r in ctx.results.values() if r["status"] == "ok"]
    print(f"\n{len(done)}/{len(targets)} reviews written, manifest {manifest}")

    if failed:
        print(f"FAILED: {len(failed)} hand(s); rerun to retry just those")
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        sys.exit(2)
