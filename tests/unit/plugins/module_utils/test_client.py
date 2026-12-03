# Copyright (c) CloudAfrica
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import json

import pytest

from ansible_collections.cloudafrica.cloud.plugins.module_utils.client import (
    ACTIONS,
    API_USES,
    CloudAfricaClient,
    CloudAfricaError,
    OperationError,
    OperationTimeout,
)

from ...fake_api import TOKEN, ok, problem

VMS = "/v1/vms"
START = "/v1/vms/vm-1/actions/start"
OP = "/v1/operations/op-1"


def rate_limited(reset=None, status=429):
    headers = {"Content-Type": "application/problem+json"}
    if reset is not None:
        headers["X-RateLimit-Reset"] = str(reset)
    return status, headers, {"type": "https://api.cloudafrica.net/problems/rate-limited", "status": status}


def accepted(op="op-1"):
    return ok({"operationId": op}, 202, {"Location": "/v1/operations/" + op})


# -- retries ----------------------------------------------------------------


def test_429_waits_for_a_reset_delta(api, make_client):
    client = make_client()
    api.on("GET", VMS, rate_limited(7), ok({"data": []}))
    assert client.list_vms() == []
    assert client.sleeps == [7.0]


def test_429_waits_for_an_epoch_reset(api, make_client):
    client = make_client(now=1_700_000_000.0)
    api.on("GET", VMS, rate_limited(1_700_000_012), ok({"data": []}))
    client.list_vms()
    assert client.sleeps == [12.0]


def test_429_wait_is_capped_and_floored(api, make_client):
    client = make_client()
    api.on("GET", VMS, rate_limited(1_700_009_999), rate_limited(0), ok({"data": []}))
    client.list_vms()
    assert client.sleeps == [60.0, 1.0]


def test_429_without_a_reset_backs_off(api, make_client):
    client = make_client(jitter="high")
    api.on("GET", VMS, rate_limited(), rate_limited(), ok({"data": []}))
    client.list_vms()
    assert client.sleeps == [1.0, 2.0]


def test_503_backs_off_exponentially_with_jitter(api, make_client):
    client = make_client(jitter="low")
    api.on("GET", VMS, *([problem("upstream-unavailable", 503)] * 5), ok({"data": []}))
    client.list_vms()
    assert client.sleeps == [0.5, 1.0, 2.0, 4.0, 8.0]


def test_backoff_is_capped_at_30_seconds(make_client):
    client = make_client(jitter="high")
    assert client._backoff(10) == 30.0
    assert client._backoff(5) == 30.0
    assert client._backoff(4) == 16.0


def test_the_transient_budget_is_five_retries(api, make_client):
    client = make_client()
    api.on("GET", VMS, *([problem("upstream-unavailable", 503)] * 10))
    with pytest.raises(CloudAfricaError) as exc:
        client.list_vms()
    assert exc.value.status == 503
    assert len(api.seen("GET", VMS)) == 6


def test_429_and_503_and_idempotency_in_progress_share_one_budget(api, make_client):
    client = make_client()
    api.on(
        "GET",
        VMS,
        rate_limited(1),
        problem("upstream-unavailable", 503),
        problem("idempotency-in-progress", 409),
        rate_limited(1),
        problem("upstream-unavailable", 503),
        rate_limited(1),
    )
    with pytest.raises(CloudAfricaError) as exc:
        client.list_vms()
    assert exc.value.status == 429
    assert len(api.seen("GET", VMS)) == 6


def test_idempotency_in_progress_retries_with_the_same_key(api, make_client):
    client = make_client()
    api.on("POST", START, problem("idempotency-in-progress", 409), problem("idempotency-in-progress", 409), accepted())
    client.vm_action("vm-1", "start")
    keys = [r["headers"]["idempotency-key"] for r in api.seen("POST", START)]
    assert len(keys) == 3 and len(set(keys)) == 1


def test_each_write_gets_its_own_key_and_reads_get_none(api, make_client):
    client = make_client()
    api.on("POST", START, accepted(), accepted())
    api.on("GET", VMS, ok({"data": []}))
    client.vm_action("vm-1", "start")
    client.vm_action("vm-1", "start")
    client.list_vms()
    first, second = (r["headers"]["idempotency-key"] for r in api.seen("POST", START))
    assert first != second
    assert "idempotency-key" not in api.seen("GET", VMS)[0]["headers"]


def not_ready(retry_after=None):
    headers = {"Content-Type": "application/problem+json"}
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return 409, headers, {"type": "https://api.cloudafrica.net/problems/resource-not-ready", "status": 409}


def test_resource_not_ready_waits_for_retry_after_clamped(api, make_client):
    client = make_client()
    api.on("POST", START, not_ready(5), not_ready(0), not_ready(900), not_ready(), accepted())
    client.vm_action("vm-1", "start")
    assert client.sleeps == [5.0, 1.0, 60.0, 30.0]


def test_resource_not_ready_has_its_own_budget_of_twenty(api, make_client):
    client = make_client()
    api.on("POST", START, *([not_ready(1)] * 30))
    with pytest.raises(CloudAfricaError) as exc:
        client.vm_action("vm-1", "start")
    assert exc.value.type == "resource-not-ready"
    assert len(api.seen("POST", START)) == 21


def test_not_ready_does_not_spend_the_transient_budget(api, make_client):
    client = make_client()
    api.on("POST", START, *([problem("upstream-unavailable", 503)] * 5), *([not_ready(1)] * 3), accepted())
    client.vm_action("vm-1", "start")
    assert len(api.seen("POST", START)) == 9


@pytest.mark.parametrize(
    "reply",
    [
        problem("bad-request", 400),
        problem("forbidden", 403),
        problem("not-found", 404),
        problem("conflict", 409),
        problem("internal", 500),
        (502, {}, b"<html>bad gateway</html>"),
    ],
)
def test_no_retry_on_any_other_status(api, make_client, reply):
    client = make_client()
    api.on("GET", VMS, reply)
    with pytest.raises(CloudAfricaError):
        client.list_vms()
    assert len(api.seen("GET", VMS)) == 1
    assert client.sleeps == []


def test_backup_sends_an_empty_json_body(api, make_client):
    api.on("POST", "/v1/vms/vm-1/actions/backup", accepted())
    make_client().vm_action("vm-1", "backup")
    sent = api.seen("POST")[0]
    assert sent["headers"]["content-type"] == "application/json"
    assert json.loads(sent["body"]) == {}


@pytest.mark.parametrize("action", ACTIONS)
def test_an_action_sends_a_body_only_when_api_uses_declares_one(api, make_client, action):
    path = "/v1/vms/vm-1/actions/" + action.replace("_", "-")
    api.on("POST", path, accepted())
    make_client().vm_action("vm-1", action)
    sent = api.seen("POST")[0]["body"]
    assert (sorted(json.loads(sent)) if sent else None) == API_USES[action].get("body")


def test_action_throttled_is_not_retried_and_keeps_its_detail(api, make_client):
    client = make_client()
    detail = "A backup of this VM was started too recently. Try again in 42 seconds."
    api.on("POST", "/v1/vms/vm-1/actions/backup", problem("action-throttled", 429, detail))
    with pytest.raises(CloudAfricaError) as exc:
        client.vm_action("vm-1", "backup")
    assert exc.value.type == "action-throttled"
    assert exc.value.status == 429
    assert exc.value.detail == detail
    assert len(api.seen("POST")) == 1
    assert client.sleeps == []


def test_429_with_an_unreadable_body_is_still_retried(api, make_client):
    client = make_client()
    api.on("GET", VMS, (429, {"X-RateLimit-Reset": "3"}, b"not json"), ok({"data": []}))
    client.list_vms()
    assert client.sleeps == [3.0]


# -- redirects and origins ---------------------------------------------------


def test_a_same_origin_redirect_is_an_error_and_is_not_followed(api, make_client):
    client = make_client()
    api.on("GET", VMS, (302, {"Location": "/v1/elsewhere"}, b""))
    api.on("GET", "/v1/elsewhere", ok({"data": []}))
    with pytest.raises(CloudAfricaError) as exc:
        client.list_vms()
    assert exc.value.type == "unexpected-redirect"
    assert api.seen("GET", "/v1/elsewhere") == []


def test_a_cross_origin_redirect_is_an_error_and_is_not_followed(api, make_client):
    client = make_client()
    api.on("GET", VMS, (307, {"Location": "https://evil.example/steal"}, b""))
    with pytest.raises(CloudAfricaError) as exc:
        client.list_vms()
    assert exc.value.type == "unexpected-redirect"
    assert len(api.requests) == 1


@pytest.mark.parametrize(
    "location",
    [
        "https://evil.example/v1/operations/op-1",
        "http://127.0.0.1:1/v1/operations/op-1",
        "//evil.example/v1/operations/op-1",
        "ftp://127.0.0.1/v1/operations/op-1",
        "v1/operations/op-1",
        "",
        "/v1/operations/op-1\r\nX-Evil: 1",
    ],
)
def test_an_unusable_or_foreign_location_is_refused_before_any_request(api, make_client, location):
    client = make_client()
    with pytest.raises(CloudAfricaError) as exc:
        client.get_operation(location)
    assert exc.value.type in ("origin-mismatch", "invalid-location")
    assert api.requests == []


def test_an_absolute_location_on_the_same_origin_is_accepted(api, make_client):
    client = make_client()
    api.on("GET", OP, ok({"id": "op-1", "state": "complete"}))
    assert client.get_operation(api.endpoint + OP)["state"] == "complete"


def test_the_token_is_sent_as_a_bearer_header_only_to_the_endpoint(api, make_client):
    client = make_client()
    api.on("GET", VMS, ok({"data": []}))
    client.list_vms()
    assert api.requests[0]["headers"]["authorization"] == "Bearer " + TOKEN


# -- endpoint and token validation ------------------------------------------


@pytest.mark.parametrize(
    "endpoint",
    ["http://api.example.com", "ftp://api.example.com", "api.example.com", "https://user:pw@api.example.com", "https://a.example/?x=1", ""],
)
def test_bad_endpoints_are_refused(endpoint):
    with pytest.raises(ValueError):
        CloudAfricaClient(TOKEN, endpoint=endpoint)


@pytest.mark.parametrize("endpoint", ["http://localhost:8080", "http://127.0.0.1:9", "http://[::1]:9", "https://api.example.com/"])
def test_good_endpoints_are_accepted(endpoint):
    assert CloudAfricaClient(TOKEN, endpoint=endpoint).endpoint == endpoint.rstrip("/")


@pytest.mark.parametrize("token", ["", "has space", "line\nbreak"])
def test_a_bad_token_is_refused_without_echoing_it(token):
    with pytest.raises(ValueError) as exc:
        CloudAfricaClient(token)
    assert token.strip() == "" or token not in str(exc.value)


# -- listing and actions -----------------------------------------------------


def test_list_vms_follows_the_cursor_with_limit_200(api, make_client):
    client = make_client()
    api.on("GET", VMS, ok({"data": [{"id": "a"}], "nextCursor": "c1"}), ok({"data": [{"id": "b"}], "nextCursor": None}))
    assert [v["id"] for v in client.list_vms()] == ["a", "b"]
    first, second = api.seen("GET", VMS)
    assert first["query"] == {"limit": "200"}
    assert second["query"] == {"limit": "200", "cursor": "c1"}


def test_a_repeated_cursor_ends_the_listing_with_an_error(api, make_client):
    client = make_client()
    api.on("GET", VMS, *([ok({"data": [], "nextCursor": "same"})] * 5))
    with pytest.raises(CloudAfricaError) as exc:
        client.list_vms()
    assert exc.value.type == "invalid-paging"


def test_get_vm_quotes_the_id(api, make_client):
    client = make_client()
    api.on("GET", "/v1/vms/a%2Fb", ok({"id": "a/b"}))
    assert client.get_vm("a/b")["id"] == "a/b"


def test_vm_action_names_and_shutdown_timeout(api, make_client):
    client = make_client()
    api.on("POST", "/v1/vms/vm-1/actions/force-stop", accepted())
    api.on("POST", "/v1/vms/vm-1/actions/shutdown", accepted("op-2"))
    stopped = client.vm_action("vm-1", "force_stop")
    shut = client.vm_action("vm-1", "shutdown", shutdown_timeout=90)
    assert stopped == {"operationId": "op-1", "location": "/v1/operations/op-1"}
    assert shut["operationId"] == "op-2"
    assert api.seen("POST", "/v1/vms/vm-1/actions/shutdown")[0]["query"] == {"timeout": "90"}


def test_an_unknown_action_is_refused(make_client):
    with pytest.raises(ValueError):
        make_client().vm_action("vm-1", "delete")


def test_a_non_json_success_body_is_an_error(api, make_client):
    client = make_client()
    api.on("GET", VMS, (200, {}, b"<html>"))
    with pytest.raises(CloudAfricaError) as exc:
        client.list_vms()
    assert exc.value.type == "invalid-response"


def test_a_connection_failure_is_a_transport_error(make_client):
    client = make_client(endpoint="http://127.0.0.1:1")
    with pytest.raises(CloudAfricaError) as exc:
        client.list_vms()
    assert exc.value.type == "transport"
    assert exc.value.status == 0


# -- waiting for an operation ------------------------------------------------


def test_wait_polls_until_complete_with_growing_jittered_delays(api, make_client):
    client = make_client(jitter="high")
    api.on("GET", OP, *([ok({"id": "op-1", "state": "pending"})] * 2), ok({"id": "op-1", "state": "running"}),
           ok({"id": "op-1", "state": "COMPLETE"}))
    op = client.wait_for_operation("/v1/operations/op-1")
    assert op["state"] == "COMPLETE"
    assert client.sleeps == [2.0, 3.0, 4.5]


def test_poll_delay_is_capped_at_ten_seconds(api, make_client):
    client = make_client(jitter="high")
    api.on("GET", OP, *([ok({"state": "running"})] * 8), ok({"state": "complete"}))
    client.wait_for_operation("/v1/operations/op-1")
    assert max(client.sleeps) == 10.0


def test_wait_raises_on_failed_with_kind_and_message(api, make_client):
    client = make_client()
    api.on("GET", OP, ok({"id": "op-1", "state": "failed", "error": {"kind": "quota", "message": "no capacity"}}))
    with pytest.raises(OperationError) as exc:
        client.wait_for_operation("/v1/operations/op-1")
    assert (exc.value.state, exc.value.kind, exc.value.message, exc.value.operation_id) == ("failed", "quota", "no capacity", "op-1")


def test_wait_raises_on_cancelled(api, make_client):
    client = make_client()
    api.on("GET", OP, ok({"id": "op-1", "state": "cancelled"}))
    with pytest.raises(OperationError) as exc:
        client.wait_for_operation("/v1/operations/op-1")
    assert exc.value.state == "cancelled"


def test_wait_times_out_and_names_the_operation(api, make_client):
    client = make_client(jitter="high")
    api.on("GET", OP, *([ok({"id": "op-1", "state": "running"})] * 50))
    with pytest.raises(OperationTimeout) as exc:
        client.wait_for_operation("/v1/operations/op-1", timeout=20)
    assert exc.value.operation_id == "op-1"
    assert sum(client.sleeps) <= 20.0


def test_a_404_while_waiting_is_an_error(api, make_client):
    client = make_client()
    api.on("GET", OP, ok({"state": "running"}), problem("not-found", 404))
    with pytest.raises(CloudAfricaError) as exc:
        client.wait_for_operation("/v1/operations/op-1")
    assert exc.value.status == 404


def test_an_unknown_state_is_an_error(api, make_client):
    client = make_client()
    api.on("GET", OP, ok({"state": "weird"}))
    with pytest.raises(CloudAfricaError) as exc:
        client.wait_for_operation("/v1/operations/op-1")
    assert exc.value.type == "unexpected-operation-state"


def test_operation_ids_with_slashes_are_polled_unescaped(api, make_client):
    client = make_client()
    api.on("GET", "/v1/operations/vm.start/abc", ok({"state": "complete"}))
    client.wait_for_operation("/v1/operations/vm.start/abc")
    assert api.requests[0]["path"] == "/v1/operations/vm.start/abc"


# -- the token never leaves the client --------------------------------------


def test_the_token_is_in_no_exception_message_or_body(api, make_client):
    client = make_client()
    errors = []
    api.on("GET", VMS, problem("forbidden", 403, "no", extra="x"), (500, {}, TOKEN.encode()))
    for attempt in range(2):
        try:
            client.list_vms()
        except CloudAfricaError as exc:
            errors.append(exc)
    for call in (lambda: client.get_operation("https://evil.example/x"), lambda: make_client(endpoint="http://127.0.0.1:1").list_vms()):
        try:
            call()
        except CloudAfricaError as exc:
            errors.append(exc)
    assert len(errors) == 4
    for exc in errors:
        assert TOKEN not in str(exc)
        assert TOKEN not in repr(exc)
        assert TOKEN not in json.dumps(exc.body, default=str) or exc.status == 500


def test_list_vms_sends_each_tag_as_a_repeated_filter_on_every_page(api, make_client):
    client = make_client()
    api.on("GET", VMS, ok({"data": [], "nextCursor": "c2"}), ok({"data": []}))
    client.list_vms(tags=["env=prod", "pci"])
    first, second = api.seen("GET", VMS)
    assert first["query_all"]["tag"] == ["env=prod", "pci"]
    assert second["query_all"]["tag"] == ["env=prod", "pci"] and second["query_all"]["cursor"] == ["c2"]


def test_list_vms_without_tags_sends_no_tag_filter(api, make_client):
    client = make_client()
    api.on("GET", VMS, ok({"data": []}))
    client.list_vms()
    assert "tag" not in api.seen("GET", VMS)[0]["query_all"]


def test_a_tag_filter_is_url_encoded(api, make_client):
    client = make_client()
    api.on("GET", VMS, ok({"data": []}))
    client.list_vms(tags=["cost centre=R&D"])
    assert api.seen("GET", VMS)[0]["query_all"]["tag"] == ["cost centre=R&D"]
