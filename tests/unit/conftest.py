# Copyright (c) CloudAfrica
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import pytest

from ansible_collections.cloudafrica.cloud.plugins.module_utils.client import CloudAfricaClient

from .fake_api import TOKEN, FakeApi


@pytest.fixture
def api():
    server = FakeApi()
    yield server
    server.close()


@pytest.fixture
def make_client(api):
    """Build a client against the fake API with recorded sleeps and a controllable clock."""

    def build(jitter="low", now=1_700_000_000.0, **kwargs):
        sleeps = []
        clock = {"t": 0.0}

        def sleep(seconds):
            sleeps.append(seconds)
            clock["t"] += seconds

        jitter_fn = (lambda lo, hi: lo) if jitter == "low" else (lambda lo, hi: hi)
        client = CloudAfricaClient(
            TOKEN,
            endpoint=kwargs.pop("endpoint", api.endpoint),
            sleep=sleep,
            clock=lambda: clock["t"],
            now=lambda: now,
            jitter=jitter_fn,
            **kwargs,
        )
        client.sleeps = sleeps
        client.clock = clock
        return client

    return build
