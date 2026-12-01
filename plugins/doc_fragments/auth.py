# Copyright (c) CloudAfrica
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations


class ModuleDocFragment:
    DOCUMENTATION = r"""
options:
  token:
    description:
      - A CloudAfrica service-account token (C(cak_...)).
      - If not set, the value of the E(CLOUDAFRICA_TOKEN) environment variable is used.
    type: str
  endpoint:
    description:
      - Base URL of the CloudAfrica public API, without C(/v1).
      - If not set, the value of the E(CLOUDAFRICA_ENDPOINT) environment variable is used.
      - An C(http) endpoint is accepted only for C(localhost) or a loopback address.
    type: str
    default: https://api.cloudafrica.net
notes:
  - Create a token in the Developer section of the customer portal. Never commit it.
"""
