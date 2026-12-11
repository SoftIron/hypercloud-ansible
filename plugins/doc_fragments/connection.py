# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Common module connection documentation."""


class ModuleDocFragment:
    DOCUMENTATION = r'''
options:
  api_url:
    description:
      - HTTPS server URL including an optional port, without the API path.
      - Falls back to the HYPERCLOUD_URL environment variable.
    type: str
    required: true
  username:
    description:
      - Login username. Required with password unless token is supplied.
      - Falls back to the HYPERCLOUD_USERNAME environment variable.
    type: str
  password:
    description:
      - Login password.
      - Falls back to the HYPERCLOUD_PASSWORD environment variable.
    type: str
  token:
    description:
      - Existing Manifold token. Mutually exclusive with login credentials.
      - Falls back to the HYPERCLOUD_TOKEN environment variable.
    type: str
  validate_certs:
    description: Validate the server TLS certificate.
    type: bool
    default: true
  timeout:
    description: Timeout in seconds for each HTTP request.
    type: int
    default: 30
'''
