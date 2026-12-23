# Resource coverage

VM discovery and the power lifecycle have user-reported live validation on one
deployment. The product version was not recorded; host inventory and other
operations have no confirmed live result here.
Required permission names must be verified against the target deployment.

| Resource / operation | Method and route under /manifold-api | Status | Permission requirement | Live-tested version |
| --- | --- | --- | --- | --- |
| Login | GET /login | Implemented | Valid credentials | Not established |
| List VMs | GET /v2/cloud/instance | vm_info, legacy module, inventory | VM read access; exact role unverified | Not established |
| Read VM | GET /v2/cloud/instance/{id} | vm_info and power polling | VM read access; exact role unverified | Not established |
| VM power action | PATCH /v2/cloud/instance/{id}/action | vm_power with polling; legacy submission only | VM operate access; exact role unverified | Not established |
| List hosts | GET /v2/cloud/host | Implemented in inventory | Host read access; exact role unverified | Not established |
| Template/network/image/datastore discovery | GET /v2/cloud/{resource}[/{id}] | Dedicated info modules; offline verified | Read access; exact roles unverified | Not established |
| VM creation | PATCH /v2/cloud/template/{id}/instantiate | Template-based vm module; held VM with explicit disk and NIC confirmed live by the user on 2026-12-23 | Template instantiate access; exact role unverified | Core 6.4.0.1 |
| VM sizing | PATCH /v2/cloud/instance/{id}/size | Managed CPU/VCPU/memory; optional shutdown | Resize access; exact role unverified | Not established |
| VM metadata and placement expressions | PATCH /v2/cloud/instance/{id}/template | Merge supplied user attributes; no migration | VM update access; exact role unverified | Not established |
| VM rename | PATCH /v2/cloud/instance/{id}/name | By explicit vm_id | VM update access; exact role unverified | Not established |
| VM deletion | PATCH /v2/cloud/instance/{id}/action | terminate or terminate-hard; explicit disk policy; terminate-hard, and delete recovery of a VM that failed to boot (PATCH /recover), confirmed live by the user on 2026-12-23 | VM terminate access; exact role unverified | Core 6.4.0.1 |
| VM disk attach/detach/grow | POST /v2/cloud/instance/{id}/disk; DELETE /disk/{disk}; PATCH /disk/{disk}/size | vm_disk; offline verified | VM/disk operate access; exact role unverified | Not established |
| VM NIC attach/detach | POST /v2/cloud/instance/{id}/nic; DELETE /nic/{nic} | vm_nic; offline verified | VM/network operate access; exact role unverified | Not established |
| Template/image lifecycle | POST/PATCH/DELETE /v2/cloud/{template,image}; POST /{id}/clone; PATCH /{id}/name | template, image; import and persistence options | Resource create/manage/delete; exact roles unverified | Not established |
| Network/security-group/router lifecycle | POST/PATCH/DELETE /v2/cloud/{network,security-group,router}; PATCH /{id}/name (security-group: /{id}/rename) | Focused modules; SG clone and commit | Resource create/manage/delete; exact roles unverified | Not established |
| Host status/capacity | POST /v2/cloud/host/{id}/status; GET /host[/{id}] | host, host_info; explicit numeric mapping | Host administer/read; exact roles unverified | Not established |
| VM migration | PATCH /v2/cloud/instance/{id}/move | vm_migrate; verified history observation | VM migration and target host access; exact roles unverified | Not established |
| User/group lifecycle and discovery | POST/PATCH/DELETE /v2/cloud/{user,group}; GET list/by-ID | user, group and info modules | Tenant administration; exact roles unverified | Not established |
| User password/enable/membership | PATCH /user/{id}/{password,enable}; POST/DELETE /user/{id}/group/{group} | Explicit rotation and secondary membership | User administer access; exact roles unverified | Not established |
| Ownership/permissions | PATCH /v2/cloud/{resource}/{id}/{ownership,permissions} (security-group: {chown,chmod}) | ownership, permissions; VM groups confirmed live by the user on 2026-12-23 | Resource administer access; exact roles unverified | VM groups: core 6.4.0.1 |
| User/group quotas | POST /v2/cloud/{user,group}/{id}/quota | quota; merges supplied limits; user VM limits confirmed live by the user on 2026-12-23 | Quota administration; exact roles unverified | Core 6.4.0.1 |
| Router instances and NICs | PATCH /v2/cloud/router/{id}/instantiate; POST /router/{id}/nic; DELETE /router/{id}/nic/{nic} | router_instantiate (two held instances) and router_nic (add/remove without instances) confirmed live by the user on 2026-12-23 | Router manage and network use access; exact roles unverified | Core 6.4.0.1 |
| Image type and enablement | PATCH /v2/cloud/image/{id}/{type,enable} | image; confirmed live by the user on 2026-12-23 | Image manage access; exact roles unverified | Core 6.4.0.1 |
| Group administrators, primary group | PATCH /v2/cloud/group/{id}/admin; DELETE /group/{id}/admin/{user}; PATCH /user/{id}/group/{group} | group_admin, user_group; confirmed live by the user on 2026-12-23 | Tenant administration; exact roles unverified | Core 6.4.0.1 |
| Default quotas | GET/PATCH /v2/cloud/{user,group}/quota | default_quota; offline verified | Quota administration; exact roles unverified | Not established |
| Platform discovery | GET /v2/cloud/{cluster,datacenter,zone}[/{id}]; GET /system/version | cluster_info, datacenter_info, zone_info, system_info; confirmed live by the user on 2026-12-23 | Platform read access; exact roles unverified | Core 6.4.0.1 |
| Resource locks | PATCH /v2/cloud/{instance,template,image,network,router,instance-group,market/app}/{id}/{lock,unlock} | lock; level is write-only; networks, VMs, and VM groups confirmed live by the user on 2026-12-23 | Resource manage/admin access; exact roles unverified | Networks, VMs, and VM groups: core 6.4.0.1 |
| Network address ranges | POST/PATCH /v2/cloud/network/{id}/address-range; DELETE /address-range/{range}[/free] | network_address_range; IPv4 add, resize, and remove confirmed live by the user on 2026-12-23 | Network administer access; exact roles unverified | Core 6.4.0.1 |
| Network leases | PATCH /v2/cloud/network/{id}/{hold,release} | network_lease; hold and release confirmed live by the user on 2026-12-23 | Network manage access; exact roles unverified | Core 6.4.0.1 |
| VM deployment and recovery | PATCH /v2/cloud/instance/{id}/{deploy,recover} | vm_deploy confirmed live by the user on 2026-12-23; vm_recover offline verified | VM administer access; exact roles unverified | vm_deploy: core 6.4.0.1 |
| VM NIC security groups | POST /v2/cloud/instance/{id}/nic/{nic}/security-group/{group} | vm_nic security_groups; attach only; the route was confirmed live by the user on 2026-12-23 | VM manage and security-group use access; exact roles unverified | Core 6.4.0.1 |
| Save VM disk as image | POST /v2/cloud/instance/{id}/disk/{disk}/image | vm_disk_image; reuses an existing name; powered-off VM confirmed live by the user on 2026-12-23 | VM manage and image create access; exact roles unverified | Core 6.4.0.1 |
| Local image upload | POST /v3-preview/upload; HEAD/PATCH /v3-preview/upload/{id}; POST /v2/cloud/image | image_upload; 100 MB ISO upload and registration confirmed live by the user on 2026-12-23 | Image create access; exact roles unverified | Core 6.4.0.1 |
| Image snapshots | DELETE /v2/cloud/image/{id}/snapshot/{snapshot}; PATCH /{revert,flatten} | image_snapshot; restore/flatten submission only | Image manage access; exact roles unverified | Not established |
| Encoded ACLs | GET/POST /v2/cloud/acl; DELETE /acl/{id} | acl; tuple reconciliation | ACL administration; exact roles unverified | Not established |
| VM/disk snapshots | POST/DELETE /v2/cloud/instance/{id}/[disk/{disk}/]snapshot[/{snapshot}]; PATCH /{snapshot}/revert | Snapshot modules; restore submission only | Snapshot operate access; exact roles unverified | Not established |
| VM schedules | POST/PATCH /v2/cloud/instance/{id}/schedule; DELETE /schedule/{schedule} | vm_schedule; absolute times | VM schedule access; exact roles unverified | Not established |
| Marketplaces/applications | POST/PATCH/DELETE /v2/cloud/market[/{id}]; POST /market/{market}/app; other app requests /market/app[/{id}] | Lifecycle and info modules | Marketplace administration; exact roles unverified | Not established |
| Additional Phase 4 discovery | GET /v2/cloud/{security-group,router,market,market/app,user,group,host}[/{id}] | Seven dedicated info modules | Resource read access; exact roles unverified | Not established |

The pinned v2 list methods have no pagination arguments. Explicit null lists
normalize to empty; responses signaling additional pages fail. Automatic paging
remains pending a verified server contract. Verify counts on larger deployments.

Reboot requires `wait: false`; its completion is not established by the verified
v2 state contract. State and action definitions are pinned in
[API compatibility](api_compatibility.md); product-version live validation is pending.

See [live validation evidence](api_compatibility.md#live-compatibility-status)
for the user-reported lifecycle result and unrecorded deployment metadata.

Provisioning limits and the opt-in acceptance workflow are documented in
[Provisioning.md](Provisioning.md). Live Phase 2 power results do not establish
provisioning or disk-retention compatibility.

Phase 4 scope and remaining dedicated API operations are detailed in
[Management.md](Management.md). Source contracts and offline fixtures do not
establish product-version compatibility. `tests/integration/management.yml`
provides an opt-in live group lifecycle test; it has not been run here.
