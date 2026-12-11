# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""VM power wait options."""


class ModuleDocFragment:
    DOCUMENTATION = r'''
options:
  wait:
    description:
      - Wait for existing transitions to settle and for the desired state after submitting an action.
      - O(state=rebooted) requires V(false), because the v2 API does not verify reboot completion.
      - Check mode reads once without waiting or submitting an action.
    type: bool
    default: true
  wait_timeout:
    description:
      - Total operation budget in seconds, including initial reads, login, submission, and polling when waiting.
      - Must be a finite positive number. Each request is capped by the remaining budget and O(timeout).
    type: float
    default: 300
  poll_interval:
    description: Seconds between polls. Must be a finite positive number.
    type: float
    default: 2
'''
