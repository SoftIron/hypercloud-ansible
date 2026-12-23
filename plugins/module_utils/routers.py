# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Virtual router instances and network interfaces observed through the router record."""
import json
import re

from ansible_collections.hypercloud.ansible.plugins.module_utils.day2 import ResourceReader, usable_id
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.template_data import matches, normalize, render


QUOTED = r'"(?:\\.|[^"\\])*"'
NIC_VECTOR = re.compile(r'^\s*NIC\s*=\s*\[((?:' + QUOTED + r'|[^"\]])*)\]', re.MULTILINE)
NIC_FIELD = re.compile(r'([A-Za-z][A-Za-z0-9_]*)\s*=\s*(' + QUOTED + r'|[^,"\]]*)')


def unquote(raw):
    raw = raw.strip()
    if raw.startswith('"'):
        try:
            return json.loads(raw, strict=False)
        except ValueError:
            return raw[1:-1]
    return raw


def router_nics(record):
    """The API exposes router NICs only as vectors in template_text."""
    text = record.get('template_text')
    if not isinstance(text, str):
        raise ManifoldError('Router response does not expose template_text, so its NICs cannot be observed')
    return [{key.upper(): unquote(value) for key, value in NIC_FIELD.findall(vector)} for vector in NIC_VECTOR.findall(text)]


class RouterOperation(ResourceReader):
    def __init__(self, client, params, check_mode=False):
        super().__init__(client, params, check_mode)
        self.root = '/v2/cloud/router/' + str(params['router_id'])

    def read(self):
        return self.read_resource('router', self.p['router_id'])


class RouterInstantiateOperation(RouterOperation):
    def __init__(self, client, params, check_mode=False):
        super().__init__(client, params, check_mode)
        self.identifier = params['router_id']
        self.instances = []
        if params.get('count', 1) < 1:
            raise ManifoldError('count must be positive')
        self.extra = normalize(params.get('attributes') or {})

    def result(self, completed=False):
        return dict(super().result(completed), instances=self.instances)

    def running(self, record):
        instances = record.get('instances', False)
        if instances is None:
            instances = []
        if not isinstance(instances, list) or any(not isinstance(item, int) or isinstance(item, bool) for item in instances):
            raise ManifoldError('Router response does not expose its instances')
        self.instances = instances
        return len(instances)

    def execute(self):
        count = self.p.get('count', 1)
        current = self.running(self.read())
        if current == count:
            return self.result(completed=True)
        if current:
            raise ManifoldError('Router already has {} instance(s), not {}; changing the count of an instantiated router is unsupported'.format(
                current, count))
        self.read_resource('template', self.p['template_id'])
        body = dict(instances=count, instance_template=self.p['template_id'], name=self.p.get('name') or '',
                    pending=self.p.get('hold', False), extra=render(self.extra))
        self.write('instantiate', self.root + '/instantiate', body)
        return self.finish(self.read, lambda record: self.running(record) >= count)


class RouterNicOperation(RouterOperation):
    def __init__(self, client, params, check_mode=False):
        super().__init__(client, params, check_mode)
        self.identifier = params.get('nic_id')
        if self.identifier is None and params.get('network_id') is None:
            raise ManifoldError('Specify nic_id or network_id')
        self.fields = normalize(params.get('attributes') or {})
        if set(self.fields) & {'NIC_ID', 'NETWORK', 'NETWORK_ID', 'IP', 'FLOATING_IP'}:
            raise ManifoldError('Use the module options rather than NIC_ID, NETWORK, NETWORK_ID, IP, or FLOATING_IP attributes')
        if params.get('network_id') is not None:
            self.fields['NETWORK_ID'] = str(params['network_id'])
        if params.get('ip'):
            self.fields['IP'] = params['ip']

    def selected(self, record):
        nics = router_nics(record)
        if self.identifier is not None:
            found = [nic for nic in nics if str(nic.get('NIC_ID')) == str(self.identifier)]
        else:
            found = [nic for nic in nics if str(nic.get('NETWORK_ID')) == self.fields['NETWORK_ID']
                     and (not self.p.get('ip') or nic.get('IP') == self.p['ip'])]
        if len(found) > 1:
            raise ManifoldError('Router has several matching NICs; specify nic_id')
        if not found:
            return None
        self.identifier = usable_id(found[0].get('NIC_ID'), 'Router NIC')
        return found[0]

    def differing(self, nic):
        changed = [key for key, value in self.fields.items() if not matches(nic.get(key), value)]
        floating = self.p.get('floating_ip')
        if floating is not None and (str(nic.get('FLOATING_IP', '')).upper() == 'YES') != floating:
            changed.append('FLOATING_IP')
        return sorted(changed)

    def execute(self):
        nic = self.selected(self.read())
        if self.p.get('state', 'present') == 'absent':
            if nic is None:
                return self.result(completed=True)
            self.write('remove_nic', '{}/nic/{}'.format(self.root, self.identifier), method='DELETE')
            return self.finish(self.read, lambda record: self.selected(record) is None)
        if nic is not None:
            changed = self.differing(nic)
            if changed:
                raise ManifoldError('Router NIC replacement is unsupported; differing fields: ' + ', '.join(changed))
            return self.result(completed=True)
        if self.p.get('nic_id') is not None:
            raise ManifoldError('Explicit nic_id is missing; the platform allocates NIC IDs')
        fields = dict(self.fields)
        if self.p.get('floating_ip'):
            fields['FLOATING_IP'] = 'YES'
        self.write('add_nic', self.root + '/nic', {'template': render({'NIC': fields})}, method='POST')
        return self.finish(self.read, lambda record: self.selected(record) is not None)
