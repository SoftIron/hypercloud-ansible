# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Common module connection options; inventory uses its option/environment API."""
from ansible.module_utils.basic import env_fallback


def connection_argument_spec():
    return dict(
        api_url=dict(type='str', required=True, fallback=(env_fallback, ['HYPERCLOUD_URL'])),
        username=dict(type='str', fallback=(env_fallback, ['HYPERCLOUD_USERNAME'])),
        password=dict(type='str', no_log=True, fallback=(env_fallback, ['HYPERCLOUD_PASSWORD'])),
        token=dict(type='str', no_log=True, fallback=(env_fallback, ['HYPERCLOUD_TOKEN'])),
        validate_certs=dict(type='bool', default=True),
        timeout=dict(type='int', default=30),
    )
