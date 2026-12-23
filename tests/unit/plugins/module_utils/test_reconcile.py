# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Unit tests for managed-field comparison (reconcile.differences)."""
import unittest

from ansible_collections.hypercloud.ansible.plugins.module_utils.reconcile import (
    context_satisfied,
    differences,
)


def instance(context_values, user_template_values=None, vcpu=2, memory=4096, name='db-postgres-1'):
    return {
        'name': name,
        'template': {
            'context': {'values': context_values},
            'vcpu': vcpu,
            'memory': memory,
        },
        'user_template': {'values': user_template_values or {}},
    }


class ContextSatisfiedTest(unittest.TestCase):
    def test_exact_match(self):
        self.assertTrue(context_satisfied('true', 'true'))

    def test_exact_mismatch(self):
        self.assertFalse(context_satisfied('static', 'dhcp'))

    def test_resolved_expression_is_satisfied(self):
        # $NAME-style expressions are resolved at instantiation; any stored value passes.
        self.assertTrue(context_satisfied('$NAME', 'db-postgres-1'))
        self.assertTrue(context_satisfied('$PASSWORD', ''))

    def test_dropped_key_is_satisfied(self):
        # Template-level keys like NETWORK are consumed by the context renderer.
        self.assertTrue(context_satisfied('YES', None))


class DifferencesTest(unittest.TestCase):
    DESIRED = {
        'name': 'db-postgres-1',
        'vcpu': 2,
        'memory': 4096,
        'metadata': {'AIBOX_STACK': 'ai-box', 'AIBOX_ROLE': 'db_postgres'},
        'context': {
            'NETWORK': 'YES',
            'SET_HOSTNAME': '$NAME',
            'SSH_PUBLIC_KEY': '$USER[SSH_PUBLIC_KEY]',
            'REPORT_READY': 'NO',
            'ENCODE_START_SCRIPT': 'true',
        },
    }

    def test_platform_rendered_context_is_settled(self):
        # The realistic instantiation result: NETWORK dropped, expressions resolved.
        vm = instance({
            'NETWORK': None,  # absent from the stored vector entirely
            'SET_HOSTNAME': 'db-postgres-1',
            'SSH_PUBLIC_KEY': 'ssh-rsa AAAA',
            'REPORT_READY': 'NO',
            'ENCODE_START_SCRIPT': 'true',
        }, user_template_values={'AIBOX_STACK': 'ai-box', 'AIBOX_ROLE': 'db_postgres'})
        vm['template']['context']['values'].pop('NETWORK', None)
        changed = differences(vm, self.DESIRED)[1]
        self.assertEqual(changed, {})

    def test_real_context_drift_still_fails(self):
        vm = instance({
            'SET_HOSTNAME': 'db-postgres-1',
            'SSH_PUBLIC_KEY': 'ssh-rsa AAAA',
            'REPORT_READY': 'YES',  # drifted from the desired NO
            'ENCODE_START_SCRIPT': 'true',
        }, user_template_values={'AIBOX_STACK': 'ai-box', 'AIBOX_ROLE': 'db_postgres'})
        changed = differences(vm, self.DESIRED)[1]
        self.assertIn('context', changed)

    def test_metadata_drift_still_fails(self):
        vm = instance({'REPORT_READY': 'NO'}, user_template_values={'AIBOX_STACK': 'other'})
        changed = differences(vm, self.DESIRED)[1]
        self.assertIn('metadata', changed)


if __name__ == '__main__':
    unittest.main()
