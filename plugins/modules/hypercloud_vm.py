#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
# GNU General Public License version 3 or later (see LICENSE).
"""List HyperCloud VMs and request power actions through Manifold."""

DOCUMENTATION = r'''
---
module: hypercloud_vm
short_description: List HyperCloud VMs and manage their power state
description:
  - Uses the Manifold API endpoints used by HyperShell.
  - Power requests are asynchronous. Returned VM data describes the state before the action.
  - Check mode reads the API and predicts changes without submitting power actions.
version_added: "0.1.0"
extends_documentation_fragment:
  - hypercloud.ansible.connection
options:
  vm_id:
    description: VM ID. Required for power operations, including ID zero.
    type: int
  name:
    description: Exact, case-sensitive name filter when listing VMs.
    type: str
  state:
    description:
      - C(info) lists VMs or retrieves one by ID.
      - C(running) sends C(resume) unless already running.
      - C(poweredoff) sends C(poweroff) unless already powered off.
      - C(stopped) sends C(stop), matching HyperShell Stop-CloudVM -Undeploy.
      - C(rebooted) sends C(reboot) on every invocation; requires a running VM.
    type: str
    choices: [info, running, poweredoff, stopped, rebooted]
    default: info
  force:
    description: Use the hard action for poweroff or reboot. Invalid for other states.
    type: bool
    default: false
author:
  - HyperCloud Ansible contributors (!UNKNOWN)
notes:
  - Run on localhost or delegate to a machine that can reach the API.
  - Authentication is per task. Username/password login retries once on HTTP 401.
  - Named string state and lcm_state fields are required for power operations.
'''

EXAMPLES = r'''
- name: List VMs
  hypercloud.ansible.hypercloud_vm:
    api_url: https://cloud.example.com
    username: "{{ hypercloud_username }}"
    password: "{{ hypercloud_password }}"
  register: result

- name: Start VM 36
  hypercloud.ansible.hypercloud_vm:
    api_url: https://cloud.example.com
    token: "{{ hypercloud_token }}"
    vm_id: 36
    state: running
'''

RETURN = r'''
vms:
  description: Matching VM objects, preserving the API fields.
  returned: always
  type: list
  elements: dict
action:
  description: API action submitted or predicted, or null when no action is needed.
  returned: always
  type: str
response:
  description: API action response; null for reads, unchanged results, or check mode.
  returned: always
  type: raw
'''

from ansible_collections.hypercloud.ansible.plugins.module_utils.vm import main


if __name__ == '__main__':
    main()
