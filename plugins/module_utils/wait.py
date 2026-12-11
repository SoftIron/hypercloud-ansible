# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""A single monotonic budget for reads, authentication, mutation, and polling."""
import math
import time

from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError


class WaitTimeout(ManifoldError):
    """The operation budget expired, possibly before another request was sent."""


class Deadline:
    def __init__(self, timeout, interval):
        if not math.isfinite(timeout) or timeout <= 0 or not math.isfinite(interval) or interval <= 0:
            raise ManifoldError('wait_timeout and poll_interval must be finite positive numbers')
        self.end = time.monotonic() + timeout
        self.interval = interval

    def remaining(self):
        remaining = self.end - time.monotonic()
        if remaining <= 0:
            raise WaitTimeout('Timed out waiting for VM operation completion')
        return remaining

    def pause(self):
        time.sleep(min(self.interval, self.remaining()))
        self.remaining()
