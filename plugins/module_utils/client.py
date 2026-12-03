# Copyright (c) CloudAfrica
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stdlib-only client for the CloudAfrica public API.

The transport policy mirrors the Go SDK (cloudafrica-go): one Idempotency-Key per
write, shared by its retries; bounded retries for 429, 503 and a conflicting
in-flight request; a separate budget for a resource that is not ready; and a
refusal to send the token anywhere but the configured endpoint.
"""

from __future__ import annotations

import ipaddress
import json
import random
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit

from ansible.module_utils.urls import open_url

DEFAULT_ENDPOINT = "https://api.cloudafrica.net"
USER_AGENT = "ansible-collection-cloudafrica"

MAX_RETRIES = 5
MAX_NOT_READY_RETRIES = 20
BACKOFF_BASE = 1.0
BACKOFF_CAP = 30.0
MAX_RATE_LIMIT_WAIT = 60.0
NOT_READY_DEFAULT_WAIT = 30.0
POLL_START = 2.0
POLL_CAP = 10.0
PAGE_LIMIT = 200
MAX_BODY = 16 * 1024 * 1024

# Everything the collection calls or reads. tools/drift_check.py checks this table
# against the pinned openapi.json, so keep it a plain literal. ``body`` lists the
# fields of a call's JSON body; a call without ``body`` sends none.
API_USES = {
    "list_vms": {
        "method": "GET",
        "path": "/v1/vms",
        "query": ["cursor", "limit", "tag"],
        "reads": {
            "CursorPagePublicVmDto": ["data", "nextCursor"],
            "PublicVmDto": [
                "id", "name", "slug", "status", "cpu", "memory", "disk", "privateIp", "publicIp",
                "image", "datacenter", "vpcName", "vpcId", "placementGroupId", "createdAt",
                "kubernetesClusterId", "tags",
            ],
        },
    },
    "get_vm": {"method": "GET", "path": "/v1/vms/{id}", "query": [], "reads": {}},
    "start": {
        "method": "POST", "path": "/v1/vms/{id}/actions/start", "query": [],
        "reads": {"OperationAccepted": ["operationId"]},
    },
    "shutdown": {"method": "POST", "path": "/v1/vms/{id}/actions/shutdown", "query": ["timeout"], "reads": {}},
    "force_stop": {"method": "POST", "path": "/v1/vms/{id}/actions/force-stop", "query": [], "reads": {}},
    "reboot": {"method": "POST", "path": "/v1/vms/{id}/actions/reboot", "query": [], "reads": {}},
    "backup": {"method": "POST", "path": "/v1/vms/{id}/actions/backup", "query": [], "body": [], "reads": {}},
    "get_operation": {
        "method": "GET",
        "path": "/v1/operations/{id}",
        "query": [],
        "reads": {"PublicOperationDto": ["id", "state", "error"], "Failure": ["kind", "message"]},
    },
}

ACTIONS = ("start", "shutdown", "force_stop", "reboot", "backup")
WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")
TERMINAL_FAILED = ("failed", "cancelled")


class CloudAfricaError(Exception):
    """An API or transport failure. Callers branch on ``type``, the problem type slug."""

    def __init__(self, status, type_, title="", detail="", body=None):
        self.status = status
        self.type = type_
        self.title = title
        self.detail = detail
        self.body = body
        super().__init__(self._message())

    def _message(self):
        text = "HTTP %s" % self.status if self.status else "request failed"
        if self.type:
            text += " %s" % self.type
        extra = ": ".join(part for part in (self.title, self.detail) if part)
        return "%s: %s" % (text, extra) if extra else text


class OperationError(Exception):
    """An operation reached ``failed`` or ``cancelled``."""

    def __init__(self, operation_id, state, kind="", message=""):
        self.operation_id = operation_id
        self.state = state
        self.kind = kind
        self.message = message
        text = "operation %s %s" % (operation_id, state)
        if kind or message:
            text += ": " + ": ".join(part for part in (kind, message) if part)
        super().__init__(text)


class OperationTimeout(Exception):
    """An operation was still running when the wait ran out."""

    def __init__(self, operation_id, seconds):
        self.operation_id = operation_id
        self.seconds = seconds
        super().__init__("operation %s did not finish within %s seconds" % (operation_id, seconds))


def _is_loopback(host):
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _origin(parts):
    port = parts.port
    if port is None:
        port = 443 if parts.scheme == "https" else 80
    return (parts.scheme, (parts.hostname or "").lower(), port)


def problem_slug(problem_type):
    return (problem_type or "").rstrip("/").rsplit("/", 1)[-1]


class CloudAfricaClient:
    def __init__(
        self,
        token,
        endpoint=DEFAULT_ENDPOINT,
        timeout=30,
        validate_certs=True,
        opener=open_url,
        sleep=time.sleep,
        clock=time.monotonic,
        now=time.time,
        jitter=random.uniform,
    ):
        if not token or any(c.isspace() or ord(c) < 32 for c in token):
            raise ValueError("token is empty or contains whitespace")
        self._token = token
        self.endpoint = self._check_endpoint(endpoint)
        self._origin = _origin(urlsplit(self.endpoint))
        self._timeout = timeout
        self._validate_certs = validate_certs
        self._opener = opener
        self._sleep = sleep
        self._clock = clock
        self._now = now
        self._jitter = jitter

    @staticmethod
    def _check_endpoint(endpoint):
        parts = urlsplit(endpoint or "")
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("endpoint must be an http(s) URL with a host")
        if parts.username is not None or parts.password is not None or parts.query or parts.fragment:
            raise ValueError("endpoint must not carry credentials, a query or a fragment")
        if parts.scheme == "http" and not _is_loopback(parts.hostname):
            raise ValueError("endpoint must use https unless its host is localhost or a loopback address")
        return endpoint.rstrip("/")

    # -- public calls -------------------------------------------------------

    def list_vms(self, tags=()):
        """Every VM the token can see, following nextCursor.

        Each entry of ``tags`` is sent as a repeated ``tag`` filter (``env`` or ``env=prod``); the VM must match all.
        """
        vms = []
        seen = set()
        cursor = None
        while True:
            query = [("limit", PAGE_LIMIT)] + [("tag", tag) for tag in tags]
            if cursor:
                query.append(("cursor", cursor))
            page = self._request("GET", "/v1/vms", query=query)[2]
            vms.extend(page.get("data") or [])
            cursor = page.get("nextCursor")
            if not cursor:
                return vms
            if cursor in seen:
                raise CloudAfricaError(0, "invalid-paging", "the API repeated a page cursor")
            seen.add(cursor)

    def get_vm(self, vm_id):
        return self._request("GET", "/v1/vms/%s" % quote(vm_id, safe=""))[2]

    def vm_action(self, vm_id, action, shutdown_timeout=None):
        """Start an action. Returns the operation: ``{"operationId", "location"}``."""
        if action not in ACTIONS:
            raise ValueError("unknown action %r" % action)
        query = {}
        if action == "shutdown" and shutdown_timeout is not None:
            query["timeout"] = int(shutdown_timeout)
        path = "/v1/vms/%s/actions/%s" % (quote(vm_id, safe=""), action.replace("_", "-"))
        # From API_USES, so tools/drift_check.py checks what is sent. The backup route answers 415 without a body.
        payload = {} if "body" in API_USES[action] else None
        _status, headers, body = self._request("POST", path, query=query, payload=payload)
        return {"operationId": body.get("operationId"), "location": headers.get("Location")}

    def get_operation(self, location):
        return self._request("GET", self._location_url(location), absolute=True)[2]

    def wait_for_operation(self, location, timeout=600):
        """Poll an operation until it completes. Raises OperationError or OperationTimeout."""
        url = self._location_url(location)
        deadline = self._clock() + timeout
        delay = POLL_START
        while True:
            op = self._request("GET", url, absolute=True)[2]
            state = str(op.get("state") or "").lower()
            if state == "complete":
                return op
            if state in TERMINAL_FAILED:
                error = op.get("error") or {}
                raise OperationError(op.get("id") or location, state, error.get("kind") or "", error.get("message") or "")
            if state not in ("pending", "running"):
                raise CloudAfricaError(0, "unexpected-operation-state", "operation %s has unexpected state %r" % (location, state))
            remaining = deadline - self._clock()
            if remaining <= 0:
                raise OperationTimeout(op.get("id") or location, timeout)
            wait = delay * 0.75 + self._jitter(0, delay * 0.25)
            self._sleep(min(wait, remaining))
            delay = min(delay * 1.5, POLL_CAP)

    # -- transport ----------------------------------------------------------

    def _location_url(self, location):
        """Resolve an operation Location against the endpoint, refusing another origin."""
        text = location or ""
        if not text or any(c.isspace() or ord(c) < 32 for c in text):
            raise CloudAfricaError(0, "invalid-location", "the API returned an unusable operation Location")
        parts = urlsplit(text)
        if parts.scheme or parts.netloc:
            if parts.scheme not in ("http", "https") or _origin(parts) != self._origin:
                raise CloudAfricaError(
                    0, "origin-mismatch", "refusing an operation Location on a different origin than the endpoint"
                )
            return text
        if not text.startswith("/"):
            raise CloudAfricaError(0, "invalid-location", "the API returned an unusable operation Location")
        return self.endpoint + text

    def _request(self, method, path, query=None, absolute=False, payload=None):
        url = path if absolute else self.endpoint + path
        if query:
            url += ("&" if "?" in url else "?") + urlencode(query)
        key = str(uuid.uuid4()) if method in WRITE_METHODS else None
        attempt = 0
        not_ready = 0
        while True:
            status, headers, raw = self._send(method, url, key, payload)
            problem = self._problem(raw) if status >= 400 else None
            wait, kind = self._retry_delay(status, headers, problem, attempt)
            if kind == "transient":
                exhausted = attempt >= MAX_RETRIES
                attempt += 1
            elif kind == "not_ready":
                exhausted = not_ready >= MAX_NOT_READY_RETRIES
                not_ready += 1
            else:
                exhausted = True
            if exhausted:
                return self._finish(status, headers, raw, problem)
            self._sleep(wait)

    def _send(self, method, url, key, payload):
        request_headers = {
            "Authorization": "Bearer " + self._token,
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        if key:
            request_headers["Idempotency-Key"] = key
        data = None
        if payload is not None:
            request_headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")
        try:
            resp = self._opener(
                url,
                method=method,
                headers=request_headers,
                data=data,
                timeout=self._timeout,
                validate_certs=self._validate_certs,
                follow_redirects="none",
            )
            try:
                return resp.getcode(), resp.headers, resp.read(MAX_BODY)
            finally:
                resp.close()
        except HTTPError as exc:
            try:
                return exc.code, exc.headers, exc.read(MAX_BODY)
            finally:
                exc.close()
        except URLError as exc:
            raise CloudAfricaError(0, "transport", "could not reach the API", str(exc.reason)) from None
        except OSError as exc:
            raise CloudAfricaError(0, "transport", "could not reach the API", exc.__class__.__name__) from None

    @staticmethod
    def _problem(raw):
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
        except (ValueError, UnicodeDecodeError):
            return {}
        return body if isinstance(body, dict) else {}

    def _finish(self, status, headers, raw, problem):
        if 300 <= status < 400:
            raise CloudAfricaError(status, "unexpected-redirect", "the API answered with a redirect, which is refused")
        if status >= 400:
            raise CloudAfricaError(
                status,
                problem_slug(problem.get("type")),
                str(problem.get("title") or ""),
                str(problem.get("detail") or ""),
                problem,
            )
        if not raw:
            return status, headers, {}
        try:
            body = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise CloudAfricaError(status, "invalid-response", "the API returned a body that is not JSON") from None
        return status, headers, body if isinstance(body, dict) else {}

    def _retry_delay(self, status, headers, problem, attempt):
        slug = problem_slug((problem or {}).get("type"))
        if status == 429:
            if slug == "action-throttled":
                return 0, None
            wait = self._rate_limit_wait(headers)
            return (wait if wait is not None else self._backoff(attempt)), "transient"
        if status == 503:
            return self._backoff(attempt), "transient"
        if status == 409:
            if slug == "idempotency-in-progress":
                return self._backoff(attempt), "transient"
            if slug == "resource-not-ready":
                wait = self._retry_after(headers)
                return (wait if wait is not None else NOT_READY_DEFAULT_WAIT), "not_ready"
        return 0, None

    @staticmethod
    def _retry_after(headers):
        try:
            seconds = int((headers.get("Retry-After") or "").strip())
        except ValueError:
            return None
        if seconds < 0:
            return None
        return min(max(float(seconds), 1.0), MAX_RATE_LIMIT_WAIT)

    def _rate_limit_wait(self, headers):
        try:
            value = int((headers.get("X-RateLimit-Reset") or "").strip())
        except ValueError:
            return None
        if value < 0:
            return None
        wait = value - self._now() if value > 1_000_000_000 else float(value)
        return min(max(wait, 1.0), MAX_RATE_LIMIT_WAIT)

    def _backoff(self, attempt):
        delay = min(BACKOFF_BASE * (2 ** min(attempt, 10)), BACKOFF_CAP)
        return delay / 2 + self._jitter(0, delay / 2)
