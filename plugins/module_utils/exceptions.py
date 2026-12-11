# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Errors shared by inventory and module adapters."""


class ManifoldError(Exception):
    """A sanitized API failure with optional HTTP and mutation context."""

    def __init__(self, message, status=None, changed=False):
        super().__init__(message)
        self.status = status
        self.changed = changed
