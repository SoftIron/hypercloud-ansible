# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compatibility name for the collection inventory plugin; install the collection first."""
from ansible_collections.hypercloud.ansible.plugins.inventory.hypercloud import (
    DOCUMENTATION as COLLECTION_DOCUMENTATION,
    InventoryModule as CollectionInventoryModule,
)

DOCUMENTATION = COLLECTION_DOCUMENTATION.replace(
    'name: hypercloud\n', 'name: hypercloud_inventory\n'
).replace('choices: [hypercloud.ansible.hypercloud]', 'choices: [hypercloud_inventory]')


class InventoryModule(CollectionInventoryModule):
    NAME = 'hypercloud_inventory'
