# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Focused resource lifecycle modules share verified v2 CRUD mechanics."""
import re

from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.image_states import BUSY, ENABLED, image_state, image_type
from ansible_collections.hypercloud.ansible.plugins.module_utils.operations import Operation
from ansible_collections.hypercloud.ansible.plugins.module_utils.resources import action_route, resource_records, scoped, RESOURCE_PATHS
from ansible_collections.hypercloud.ansible.plugins.module_utils.template_data import matches, normalize, render, resource_tree
from ansible_collections.hypercloud.ansible.plugins.module_utils.wait import WaitTimeout


SPECS = {
    'template': dict(field='data', response='template', clone=True),
    'image': dict(field='template', response='image', clone=True),
    'network': dict(field='template', response='network'),
    'security_group': dict(field='template', response='security_group', clone=True),
    'router': dict(field='template', response='router'),
    'marketplace': dict(field='template', response='market'),
    'marketplace_app': dict(field='template', response='market_app'),
    'user': dict(field='template', response='user'),
    'group': dict(field='template', response='group'),
    'vm_group': dict(field='template', response='group'),
}


class ResourceOperation(Operation):
    def __init__(self, client, params, kind, check_mode=False):
        super().__init__(client, params, check_mode)
        self.kind, self.spec = kind, SPECS[kind]
        self.root = '/v2/cloud/' + RESOURCE_PATHS.get(kind, kind)
        self.desired = normalize(params.get('attributes') or {})
        if 'NAME' in self.desired:
            raise ManifoldError('Use name rather than attributes.NAME')
        if params.get('name') is not None:
            if not params['name'].strip():
                raise ManifoldError('name must not be empty')
            self.desired['NAME'] = params['name']
        if kind == 'image' and params.get('image_type') and 'TYPE' in self.desired:
            raise ManifoldError('Use either image_type or attributes.TYPE')
        if kind == 'vm_group':
            self._vm_group_fields(params)
        if self.identifier is None and params.get('name') is None:
            raise ManifoldError('Specify resource_id or name')
        if params.get('source_id') is not None and not self.spec.get('clone'):
            raise ManifoldError('Cloning is unsupported for this resource')
        if kind == 'user' and params.get('update_password') == 'always' and params.get('target_password') is None:
            raise ManifoldError('target_password is required for explicit password rotation')
        if kind == 'user' and any(value < 0 for value in (params.get('group_ids') or [])):
            raise ManifoldError('group_ids must be nonnegative')
        if kind == 'user' and params.get('target_password'):
            self.client.remember_secret(params['target_password'])

    def _vm_group_fields(self, params):
        roles = []
        for role in params.get('roles') or []:
            if not role.get('name') or not role['name'].strip():
                raise ManifoldError('Each VM group role requires a nonempty name')
            item = dict(NAME=role['name'])
            for key in ('policy', 'host_affined', 'host_anti_affined'):
                value = role.get(key)
                if value is None:
                    continue
                if key == 'policy':
                    item['POLICY'] = value.upper()
                else:
                    if any(isinstance(host, bool) or host < 0 for host in value):
                        raise ManifoldError(key + ' must list nonnegative host IDs')
                    item[key.upper()] = ','.join(str(host) for host in value)
            roles.append(item)
        names = [item['NAME'] for item in roles]
        if len(set(names)) != len(names):
            raise ManifoldError('VM group role names must be unique')
        if roles:
            self.desired['ROLE'] = roles
        for key in ('affined', 'anti_affined'):
            if params.get(key) is not None:
                unknown = [name for name in params[key] if names and name not in names]
                if unknown:
                    raise ManifoldError(key + ' references undefined roles: ' + ', '.join(unknown))
                self.desired[key.upper()] = ','.join(params[key])

    def read(self, missing=False):
        try:
            records = resource_records(self.client, self.kind, self.identifier, deadline=self.deadline)
        except ManifoldError as exc:
            if missing and exc.status == 404:
                return None
            raise
        record = records[0]
        if record.get('id', record.get('ID')) != self.identifier:
            raise ManifoldError('Resource read returned an unexpected ID')
        return record

    def lookup(self):
        by_name = self.identifier is None
        if by_name:
            records = scoped(resource_records(self.client, self.kind, deadline=self.deadline), self.p['name'],
                             self.p.get('user_id'), self.p.get('group_id'))
            if len(records) > 1:
                raise ManifoldError('Resource name is ambiguous; select an ID or narrow the owner/group scope')
            if not records:
                return None
            self.identifier = records[0].get('id')
            if not isinstance(self.identifier, int) or isinstance(self.identifier, bool) or self.identifier < 0:
                raise ManifoldError('Selected resource has no usable ID')
        record = self.read(missing=True)
        if record is not None and by_name and record.get('name') != self.p['name']:
            raise ManifoldError('Resource name changed during lookup; inspect identity before retrying')
        if record is not None and not scoped([record], user_id=self.p.get('user_id'), group_id=self.p.get('group_id')):
            raise ManifoldError('Resource ID is outside the selected scope')
        return record

    def write_root(self, record=None):
        if self.kind != 'marketplace_app':
            return self.root
        market = self.p.get('market_id')
        if record is not None:
            if market is not None and record.get('marketplace_id') != market:
                raise ManifoldError('Application does not belong to market_id')
            return self.root
        if market is None:
            raise ManifoldError('market_id is required to create a marketplace application')
        # Only allocation is nested under the parent marketplace.
        return '/v2/cloud/market/{}/app'.format(market)

    def create(self):
        p = self.p
        if p.get('resource_id') is not None:
            raise ManifoldError('Explicit resource_id is missing; creation requires name')
        if p.get('user_id') is not None or p.get('group_id') is not None:
            raise ManifoldError('Owner/group scopes select existing resources; creation uses the authenticated owner')
        if not p.get('name'):
            raise ManifoldError('name is required to create')
        source = p.get('source_id')
        path = self.write_root()
        if source is not None:
            resource_records(self.client, self.kind, source, deadline=self.deadline)
            path += '/{}/clone'.format(source)
            body = {'name': p['name']}
            if self.kind == 'template':
                body['disk'] = p.get('disk_copy', False)
            if self.kind == 'image' and p.get('datastore_id') is not None:
                body['datastore'] = p['datastore_id']
        elif self.kind == 'user':
            if p.get('target_password') is None:
                raise ManifoldError('target_password is required when creating a user')
            if not p.get('group_ids'):
                # The backend rejects an omitted or empty group array.
                raise ManifoldError('group_ids must list at least one group when creating a user')
            body = dict(username=p['name'], password=p['target_password'], gids=p['group_ids'])
            if p.get('auth_driver'):
                body['auth'] = p['auth_driver']
        elif self.kind == 'group':
            body = dict(name=p['name'])
        else:
            body = {self.spec['field']: render(self.desired)}
            if self.kind == 'image':
                if p.get('image_type'):
                    body['template'] = render(dict(self.desired, TYPE=p['image_type']))
                if p.get('datastore_id') is None:
                    raise ManifoldError('datastore_id is required for image import/creation')
                body.update(datastore=p['datastore_id'], enforce_capacity=p.get('enforce_capacity', True))
            if self.kind == 'network' and p.get('cluster_id') is not None:
                body['cluster'] = p['cluster_id']
        response = self.write('clone' if source is not None else 'create', path, body, method='POST')
        if self.check:
            return None
        identifier = response.get(self.spec['response']) if isinstance(response, dict) else None
        if not isinstance(identifier, int) or isinstance(identifier, bool) or identifier < 0:
            raise ManifoldError('Creation accepted without a usable resource ID; inspect by name before retrying')
        self.identifier = identifier
        if not p.get('wait', True):
            return None
        self.poll(lambda: self.read(missing=True), lambda record: record is not None)
        record = self.observation
        if record.get('name') != p['name']:
            raise ManifoldError('Creation response refers to an unexpected resource name')
        return record

    def extras(self, record):
        p = self.p
        if self.kind == 'user':
            if p.get('auth_driver') is not None and record.get('auth_driver') != p['auth_driver']:
                raise ManifoldError('auth_driver changes are unsupported; this option is creation-only')
            if p.get('enabled') is not None and record.get('enabled') != p['enabled']:
                self.write('enable', self.root + '/{}/enable'.format(self.identifier), {'enable': p['enabled']})
            if p.get('update_password') == 'always':
                if p.get('target_password') is None:
                    raise ManifoldError('target_password is required for explicit password rotation')
                self.write('password', self.root + '/{}/password'.format(self.identifier), {'password': p['target_password']})
        if self.kind == 'security_group' and p.get('commit') and 'update' in self.actions:
            self.write('commit', self.root + '/{}/commit'.format(self.identifier), {'all': True})
        if self.kind == 'image' and p.get('persistent') is not None:
            actual = record.get('persistent')
            if not isinstance(actual, (int, bool)) or actual not in (0, 1):
                raise ManifoldError('Image persistence is not observable as a boolean or 0/1')
            if bool(actual) != p['persistent']:
                self.write('persistent', self.root + '/{}/persistent'.format(self.identifier), {'persistent': p['persistent']})
        if self.kind == 'image' and p.get('image_type') and image_type(record) != p['image_type']:
            self.write('type', self.root + '/{}/type'.format(self.identifier), {'type': p['image_type']})
        if self.kind == 'image' and p.get('enabled') is not None:
            if image_state(record) in BUSY:
                self.poll(self.read, lambda current: image_state(current) not in BUSY)
                record = self.observation
            state = image_state(record)
            if not self.enabled_reached(state):
                if state != ('disabled' if p['enabled'] else 'ready'):
                    raise ManifoldError('Image cannot be {} while its state is {}'.format('enabled' if p['enabled'] else 'disabled', state))
                self.write('enable' if p['enabled'] else 'disable', self.root + '/{}/enable'.format(self.identifier), {'enable': p['enabled']})

    def enabled_reached(self, state):
        return state in ENABLED if self.p['enabled'] else state == 'disabled'

    def poll(self, read, ready):
        try:
            super().poll(read, ready)
        except WaitTimeout as exc:
            # Names only: attribute values may be sensitive.
            record = self.observation
            if isinstance(record, dict):
                tree = resource_tree(record)
                stuck = sorted(key for key, value in self.desired.items() if not matches(tree.get(key), value))
                if stuck:
                    detail = ' Not converged: ' + ', '.join(stuck) + '.'
                    for key in stuck:
                        if isinstance(self.desired[key], list):
                            detail += ' {} desired {} entries, observed {}.'.format(
                                key, len(self.desired[key]), len(tree.get(key) or []) if isinstance(tree.get(key), list) else 'none')
                    raise WaitTimeout(str(exc) + detail) from exc
            raise

    def ready(self, record):
        if self.kind == 'security_group' and record is not None and self.p.get('commit'):
            if record.get('error_instances'):
                raise ManifoldError('Security-group propagation reports failed instances')
            if record.get('outdated_instances') or record.get('updating_instances'):
                return False
        if record is None or not matches(resource_tree(record), self.desired):
            return False
        if self.kind == 'user' and self.p.get('enabled') is not None and record.get('enabled') != self.p['enabled']:
            return False
        if self.kind == 'image' and self.p.get('persistent') is not None:
            actual = record.get('persistent')
            if not isinstance(actual, (int, bool)) or actual not in (0, 1):
                raise ManifoldError('Image persistence is not observable as a boolean or 0/1')
            if bool(actual) != self.p['persistent']:
                return False
        if self.kind == 'image' and self.p.get('image_type') and image_type(record) != self.p['image_type']:
            return False
        if self.kind == 'image' and self.p.get('enabled') is not None and not self.enabled_reached(image_state(record)):
            return False
        return True

    def execute(self):
        record = self.lookup()
        if self.p.get('state', 'present') == 'absent':
            if record is None:
                return self.result(completed=True)
            path = self.write_root(record) + '/' + str(self.identifier)
            self.write('delete', path, method='DELETE')
            if self.check or not self.p.get('wait', True):
                return self.result()
            self.poll(lambda: self.read(missing=True), lambda value: value is None)
            return self.result(completed=True)
        if record is None:
            try:
                record = self.create()
            except ManifoldError as exc:
                taken = re.search(r'already taken by VMGroup (\d+)', str(exc)) if self.kind == 'vm_group' else None
                if taken is None:
                    raise
                # Live quirk: the instance-group list endpoint can stay empty while the
                # name check still knows the group, so lookup-by-name never finds it and
                # create fails on the collision. Recover the ID and reconcile by ID.
                self.identifier = int(taken.group(1))
                self.submitted, self.unknown, self.pending = False, False, None
                record = self.read()
                # Adopt the colliding group only if it really carries the requested name.
                if record is None or record.get('name', record.get('Name')) not in (None, self.p['name']):
                    raise
            if record is None:
                return self.result()
        # Validate creation-only settings before performing any partial updates.
        if self.kind == 'user' and self.p.get('auth_driver') is not None and record.get('auth_driver') != self.p['auth_driver']:
            raise ManifoldError('Changing auth_driver on an existing user is unsupported')
        tree = resource_tree(record)
        if 'NAME' in self.desired and record.get('name') != self.desired['NAME']:
            if self.kind in ('user', 'group'):
                raise ManifoldError('User/group rename has no verified endpoint')
        changed = {key: value for key, value in self.desired.items() if not matches(tree.get(key), value)}
        name = changed.pop('NAME', None)
        root = self.write_root(record) + '/' + str(self.identifier)
        if changed:
            # The v2 application update route is published with a trailing slash; redirects are not followed.
            self.write('update', root + '/' if self.kind == 'marketplace_app' else root, {self.spec['field']: render(changed), 'merge': True})
        if name is not None:
            self.write('rename', root + '/' + action_route(self.kind, 'name'), {'name': name})
        self.extras(record)
        if self.check:
            return self.result(completed=not self.actions and self.ready(record))
        if not self.actions:
            if not self.ready(record):
                self.poll(self.read, self.ready)
            return self.result(completed=True)
        if not self.p.get('wait', True):
            return self.result()
        self.poll(self.read, self.ready)
        # Password acceptance is not proof that an opaque credential changed.
        return self.result(completed='password' not in self.actions)
