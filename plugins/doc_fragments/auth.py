# Copyright (c) CloudAfrica
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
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
  - A service-account token also needs a level, C(Viewer) to read or C(Operator) for M(cloudafrica.cloud.vm_action).
"""
