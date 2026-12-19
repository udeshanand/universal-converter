import asyncio
import json
import logging
import time
import uuid
from collections import OrderedDict, deque
from typing import Any, Callable, Deque, Dict, Optional, Tuple

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from settings import Settings

logger = logging.getLogger("uniconvert")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)
logger.propagate = False

PROTECTED_POST_PATHS = frozenset(
    {"/api/convert", "/api/pdf/merge", "/api/pdf/split", "/api/pdf/compress"}
)


def log_event(event: str, **fields: Any) -> None:
    """Emit a structured, privacy-safe log line (never log user filenames or paths)."""
    payload = {"ts": round(time.time(), 3), "event": event, **fields}
    logger.info(json.dumps(payload, default=str))


class MetricsRegistry:
    """Lightweight in-process operational and security counters."""

    def __init__(self) -> None:
        self.active_jobs: int = 0
        self.total_requests: int = 0
        self.rejected_body_size: int = 0
        self.rejected_rate_limit: int = 0
        self.rejected_busy: int = 0
        self.conversions_succeeded: int = 0
        self.conversions_failed: int = 0
        self.cleanup_failures: int = 0
        self.orphan_dirs_cleaned: int = 0

    def snapshot(self) -> Dict[str, int]:
        return {
            "active_jobs": self.active_jobs,
            "total_requests": self.total_requests,
            "rejected_body_size": self.rejected_body_size,
            "rejected_rate_limit": self.rejected_rate_limit,
            "rejected_busy": self.rejected_busy,
            "conversions_succeeded": self.conversions_succeeded,
            "conversions_failed": self.conversions_failed,
            "cleanup_failures": self.cleanup_failures,
            "orphan_dirs_cleaned": self.orphan_dirs_cleaned,
        }


class BoundedRateLimiter:
    """Memory-bounded per-client and global sliding-window rate limiter."""

    def __init__(self, settings: Settings) -> None:
        self.per_min = settings.rate_limit_per_min
        self.global_per_min = settings.global_jobs_per_min
        self.capacity = settings.rate_bucket_capacity
        self._buckets: OrderedDict[str, Deque[float]] = OrderedDict()
        self._global_bucket: Deque[float] = deque()

    def _prune(self, bucket: Deque[float], now: float) -> None:
        cutoff = now - 60.0
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def check_and_record(self, client_key: str) -> Tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = time.monotonic()

        self._prune(self._global_bucket, now)
        if len(self._global_bucket) >= self.global_per_min:
            retry = max(1, int(60.0 - (now - self._global_bucket[0])) + 1)
            return False, retry

        bucket = self._buckets.get(client_key)
        if bucket is not None:
            self._prune(bucket, now)
            self._buckets.move_to_end(client_key)
            if not bucket:
                del self._buckets[client_key]
                bucket = None

        if bucket is None:
            while len(self._buckets) >= self.capacity:
                self._buckets.popitem(last=False)
            bucket = deque()
            self._buckets[client_key] = bucket

        if len(bucket) >= self.per_min:
            retry = max(1, int(60.0 - (now - bucket[0])) + 1)
            return False, retry

        bucket.append(now)
        self._global_bucket.append(now)
        return True, 0


class _BodyTooLargeError(Exception):
    pass


def _extract_client_ip(scope: Scope, trust_proxy_headers: bool) -> str:
    client = scope.get("client")
    direct_ip = client[0] if client and len(client) > 0 and client[0] else "unknown"
    if not trust_proxy_headers:
        return direct_ip
    headers = dict(scope.get("headers") or [])
    xff = headers.get(b"x-forwarded-for", b"").decode("latin-1", errors="ignore").strip()
    if not xff:
        return direct_ip
    # Use the rightmost forwarded IP added by the trusted edge proxy, not caller-prepended hops.
    parts = [p.strip() for p in xff.split(",") if p.strip()]
    return parts[-1] if parts else direct_ip


def _error_response(
    status_code: int,
    code: str,
    message: str,
    request_id: str,
    headers: Optional[Dict[str, str]] = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "requestId": request_id,
                "field": None,
            },
            # Keep `detail` for backwards compatibility with callers reading error.detail
            "detail": message,
        },
        headers=headers,
    )


class PreParseAdmissionMiddleware:
    """Pure ASGI middleware enforcing pre-parse body limits, rate limits, and concurrency."""

    def __init__(
        self,
        app: ASGIApp,
        settings_provider: Callable[[], Settings],
        metrics: MetricsRegistry,
    ) -> None:
        self.app = app
        self.settings_provider = settings_provider
        self.metrics = metrics
        self._limiter: Optional[BoundedRateLimiter] = None
        self._limiter_key: Optional[Tuple[int, int, int]] = None
        self._active_lock = asyncio.Lock()
        self._active_count = 0

    def _get_limiter(self, settings: Settings) -> BoundedRateLimiter:
        key = (
            settings.rate_limit_per_min,
            settings.global_jobs_per_min,
            settings.rate_bucket_capacity,
        )
        if self._limiter is None or self._limiter_key != key:
            self._limiter = BoundedRateLimiter(settings)
            self._limiter_key = key
        return self._limiter

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid.uuid4().hex[:16]
        scope.setdefault("state", {})
        scope["state"]["request_id"] = request_id

        method = (scope.get("method") or "GET").upper()
        path = scope.get("path") or ""

        if method != "POST" or path not in PROTECTED_POST_PATHS:
            await self.app(scope, receive, send)
            return

        settings = self.settings_provider()
        self.metrics.total_requests += 1

        # 1. Check declared Content-Length before reading any body bytes
        headers = dict(scope.get("headers") or [])
        raw_cl = headers.get(b"content-length")
        if raw_cl is not None:
            try:
                content_length = int(raw_cl.decode("ascii").strip())
                if content_length < 0:
                    raise ValueError("negative")
            except ValueError:
                resp = _error_response(400, "INVALID_CONTENT_LENGTH", "Invalid Content-Length header.", request_id)
                await resp(scope, receive, send)
                return

            if content_length > settings.max_request_body_bytes:
                self.metrics.rejected_body_size += 1
                log_event("admission_rejected", reason="content_length", request_id=request_id, bytes=content_length)
                resp = _error_response(
                    413,
                    "PAYLOAD_TOO_LARGE",
                    f"Request exceeds the {settings.max_request_body_bytes // (1024 * 1024)} MB body limit.",
                    request_id,
                )
                await resp(scope, receive, send)
                return

        # 2. Pre-parse rate limit check
        client_ip = _extract_client_ip(scope, settings.trust_proxy_headers)
        limiter = self._get_limiter(settings)
        allowed, retry_after = limiter.check_and_record(client_ip)
        if not allowed:
            self.metrics.rejected_rate_limit += 1
            log_event("admission_rejected", reason="rate_limit", request_id=request_id)
            resp = _error_response(
                429,
                "RATE_LIMITED",
                f"Rate limit exceeded ({settings.rate_limit_per_min} requests/minute). Please wait.",
                request_id,
                headers={"Retry-After": str(retry_after)},
            )
            await resp(scope, receive, send)
            return

        # 3. Pre-parse concurrency slot check
        acquired = False
        async with self._active_lock:
            if self._active_count < settings.max_concurrent_jobs:
                self._active_count += 1
                self.metrics.active_jobs = self._active_count
                acquired = True

        if not acquired:
            self.metrics.rejected_busy += 1
            log_event("admission_rejected", reason="busy", request_id=request_id)
            resp = _error_response(
                503,
                "SERVICE_BUSY",
                "Converter is currently busy with another job. Please retry shortly.",
                request_id,
                headers={"Retry-After": "5"},
            )
            await resp(scope, receive, send)
            return

        # 4. Stream-counting receive wrapper to enforce max_request_body_bytes on chunked/forged bodies
        bytes_seen = 0
        max_bytes = settings.max_request_body_bytes

        async def bounded_receive() -> Message:
            nonlocal bytes_seen
            message = await receive()
            if message["type"] == "http.request":
                chunk = message.get("body", b"")
                bytes_seen += len(chunk)
                if bytes_seen > max_bytes:
                    raise _BodyTooLargeError()
            return message

        response_started = False

        async def tracked_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, bounded_receive, tracked_send)
        except _BodyTooLargeError:
            self.metrics.rejected_body_size += 1
            log_event("admission_rejected", reason="stream_body_limit", request_id=request_id, bytes=bytes_seen)
            if not response_started:
                resp = _error_response(
                    413,
                    "PAYLOAD_TOO_LARGE",
                    f"Request body exceeds the {max_bytes // (1024 * 1024)} MB limit.",
                    request_id,
                )
                await resp(scope, receive, send)
        finally:
            async with self._active_lock:
                self._active_count = max(0, self._active_count - 1)
                self.metrics.active_jobs = self._active_count
