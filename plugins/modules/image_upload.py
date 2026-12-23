#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Focused HyperCloud image_upload module."""

DOCUMENTATION = r'''
module: image_upload
short_description: Upload a local file as a HyperCloud image
description:
- Uploads through the resumable C(v3-preview/upload) service, then registers the staged file with the v2 image API.
- Interrupted transfers resume from the server offset. Registration is never replayed.
- Use M(hypercloud.ansible.image) to manage the image afterwards.
- See docs/Management.md for API contracts, resource-specific limits, and live test instructions.
version_added: 0.6.0
extends_documentation_fragment:
- hypercloud.ansible.connection
options:
  wait:
    type: bool
    description: Wait for observable configuration or absence; not guest/application readiness.
    default: true
  wait_timeout:
    type: float
    description: Finite positive budget in seconds for observing the registered image. Each transfer request is bounded by O(timeout) instead.
    default: 300
  poll_interval:
    type: float
    description: Finite positive seconds between observations.
    default: 2
  src:
    type: path
    description: Image file on the host that runs the module, normally the controller with a local connection.
    required: true
  name:
    type: str
    description: New image name. An existing visible image with this exact name is left unchanged and nothing is uploaded.
    required: true
  datastore_id:
    type: int
    description: Image datastore that receives the image.
    required: true
  image_type:
    type: str
    description: Image type; use CDROM for ISO files.
    default: OS
    choices:
    - OS
    - CDROM
    - DATABLOCK
  attributes:
    type: dict
    description: Additional image template attributes, such as DEV_PREFIX or DESCRIPTION; values hidden.
  enforce_capacity:
    type: bool
    description: Enforce datastore capacity when registering the image.
    default: true
  staging_dir:
    type: path
    description: Server staging directory. Read from the datastore when omitted.
  upload_id:
    type: str
    description: Resume an interrupted upload of the same file, using the upload_id returned by the failed task.
  chunk_size:
    type: int
    description: MiB sent per request and held in memory, from 1 to 1024.
    default: 32
  expected_state:
    type: str
    description: Raw image state to wait for. By default, waiting ends when the import finishes and fails if the image reports an error.
author:
- HyperCloud Ansible contributors (!UNKNOWN)
attributes:
  check_mode:
    description: Read and predict without submitting changes or polling.
    support: full
  diff_mode:
    description: Configuration diffs are not returned; sensitive inputs are hidden.
    support: none
'''

EXAMPLES = r'''
- name: Upload a disk image from the controller
  hypercloud.ansible.image_upload:
    src: /srv/images/debian-13.qcow2
    name: debian-13
    datastore_id: 1

- name: Upload an installer ISO
  hypercloud.ansible.image_upload:
    src: /srv/images/installer.iso
    name: installer
    datastore_id: 1
    image_type: CDROM
'''

RETURN = r'''
resource_id:
  description: Selected or newly observed resource/child ID; null for predicted allocations.
  returned: when the operation starts
  type: int
actions:
  description: Accepted or predicted actions in execution order.
  returned: when the operation starts
  type: list
  elements: str
submitted:
  description: At least one mutation received HTTP success.
  returned: when the operation starts
  type: bool
mutation_attempted:
  description: The mutation request path was entered.
  returned: when the operation starts
  type: bool
outcome_unknown:
  description: A failed mutation may have been accepted.
  returned: when the operation starts
  type: bool
upload_id:
  description: Upload identifier, usable to resume after a failure; null when nothing was uploaded.
  returned: when the operation starts
  type: str
bytes_uploaded:
  description: Bytes accepted during this invocation.
  returned: when the operation starts
  type: int
image_state:
  description: Last observed raw image state.
  returned: when the operation starts
  type: raw
completed:
  description: Observable requested configuration/absence was confirmed; not guest readiness or opaque action completion.
  returned: when the operation starts
  type: bool
'''

from ansible_collections.hypercloud.ansible.plugins.module_utils.phase4 import main as run_module


def main():
    run_module('image_upload')


if __name__ == '__main__':
    main()
