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
| VM creation | PATCH /v2/cloud/template/{id}/instantiate | Template-based vm module; offline verified | Template instantiate access; exact role unverified | Not established |
| VM sizing | PATCH /v2/cloud/instance/{id}/size | Managed CPU/VCPU/memory; optional shutdown | Resize access; exact role unverified | Not established |
| VM metadata and placement expressions | PATCH /v2/cloud/instance/{id}/template | Merge supplied user attributes; no migration | VM update access; exact role unverified | Not established |
| VM rename | PATCH /v2/cloud/instance/{id}/name | By explicit vm_id | VM update access; exact role unverified | Not established |
| VM deletion | PATCH /v2/cloud/instance/{id}/action | terminate or terminate-hard; explicit disk policy | VM terminate access; exact role unverified | Not established |
| VM disk attach/detach/grow | POST /v2/cloud/instance/{id}/disk; DELETE /disk/{disk}; PATCH /disk/{disk}/size | vm_disk; offline verified | VM/disk operate access; exact role unverified | Not established |
| VM NIC attach/detach | POST /v2/cloud/instance/{id}/nic; DELETE /nic/{nic} | vm_nic; offline verified | VM/network operate access; exact role unverified | Not established |
| Template/image lifecycle | POST/PATCH/DELETE /v2/cloud/{template,image}; POST /{id}/clone; PATCH /{id}/name | template, image; import and persistence options | Resource create/manage/delete; exact roles unverified | Not established |
| Network/security-group/router lifecycle | POST/PATCH/DELETE /v2/cloud/{network,security-group,router}; PATCH /{id}/name | Focused modules; SG clone and commit | Resource create/manage/delete; exact roles unverified | Not established |
| Host status/capacity | POST /v2/cloud/host/{id}/status; GET /host[/{id}] | host, host_info; explicit numeric mapping | Host administer/read; exact roles unverified | Not established |
| VM migration | PATCH /v2/cloud/instance/{id}/move | vm_migrate; verified history observation | VM migration and target host access; exact roles unverified | Not established |
| User/group lifecycle and discovery | POST/PATCH/DELETE /v2/cloud/{user,group}; GET list/by-ID | user, group and info modules | Tenant administration; exact roles unverified | Not established |
| User password/enable/membership | PATCH /user/{id}/{password,enable}; POST/DELETE /user/{id}/group/{group} | Explicit rotation and secondary membership | User administer access; exact roles unverified | Not established |
| Ownership/permissions | PATCH /v2/cloud/{resource}/{id}/{ownership,permissions} | ownership, permissions | Resource administer access; exact roles unverified | Not established |
| User/group quotas | POST /v2/cloud/{user,group}/{id}/quota | quota; merges supplied limits | Quota administration; exact roles unverified | Not established |
| Encoded ACLs | GET/POST /v2/cloud/acl; DELETE /acl/{id} | acl; tuple reconciliation | ACL administration; exact roles unverified | Not established |
| VM/disk snapshots | POST/DELETE /v2/cloud/instance/{id}/[disk/{disk}/]snapshot[/{snapshot}]; PATCH /{snapshot}/revert | Snapshot modules; restore submission only | Snapshot operate access; exact roles unverified | Not established |
| VM schedules | POST/PATCH /v2/cloud/instance/{id}/schedule; DELETE /schedule/{schedule} | vm_schedule; absolute times | VM schedule access; exact roles unverified | Not established |
| Marketplaces/applications | POST/PATCH/DELETE /v2/cloud/market[/{market}/app][/{id}]; standalone app reads /market/app[/{id}] | Lifecycle and info modules | Marketplace administration; exact roles unverified | Not established |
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
