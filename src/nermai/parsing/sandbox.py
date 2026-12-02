"""Runs document parsing in a separate process with a time limit (and, on
POSIX, a memory limit), because uploaded documents are untrusted input and
PDFs/DOCX/LaTeX can be crafted to hang a parser or exhaust memory
(decompression-bomb-style attacks).

On Windows there is no cheap equivalent of RLIMIT_AS, so only the time
limit applies there; this is called out in the README's security section.
"""
from __future__ import annotations

import concurrent.futures
import os
import sys

from nermai.config import PARSER_SANDBOX_MAX_MEMORY_MB, PARSER_SANDBOX_TIMEOUT_SECONDS
from nermai.models import ParsedDocument
from nermai.parsing.base import ParseError
from nermai.parsing.dispatch import parse_file


class SandboxTimeout(ParseError):
    pass


class SandboxMemoryError(ParseError):
    pass


def _posix_memory_limit_initializer() -> None:
    if os.name != "posix":
        return
    try:
        import resource

        limit_bytes = PARSER_SANDBOX_MAX_MEMORY_MB * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit_bytes, limit_bytes))
    except Exception:
        pass  # best-effort; some platforms/containers disallow RLIMIT_AS


def parse_file_sandboxed(
    path: str,
    password: str | None = None,
    ocr: bool = False,
    timeout: float | None = None,
) -> ParsedDocument:
    timeout = timeout or PARSER_SANDBOX_TIMEOUT_SECONDS
    ctx = concurrent.futures.ProcessPoolExecutor(
        max_workers=1,
        initializer=_posix_memory_limit_initializer,
    )
    try:
        future = ctx.submit(parse_file, path, password, ocr)
        try:
            return future.result(timeout=timeout)
        except concurrent.futures.TimeoutError as exc:
            raise SandboxTimeout(
                f"Parsing timed out after {timeout}s - the file may be malformed or malicious."
            ) from exc
        except concurrent.futures.process.BrokenProcessPool as exc:
            raise SandboxMemoryError(
                "The parser process crashed or exceeded its memory limit."
            ) from exc
    finally:
        ctx.shutdown(wait=False, cancel_futures=True)
