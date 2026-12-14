# Sprint 09.1 — Enterprise Workspace Implementation

## 1. Backend Changes
- **`backend/app/enterprise/org_service.py`:**
  - Extended `OrganizationService.list_organizations()` to include `membership_role` and `membership_status` for the calling user.
  - Added `OrganizationService.switch_organization()` to validate active organization status and active `OrganizationMembership` server-side, emit an `ORGANIZATION_SWITCHED` `EnterpriseAuditEvent`, and return the authorized `{ org_id, slug, name, status, role_name, permissions }`.
- **`backend/app/api/routes_enterprise.py`:**
  - Added `POST /api/v1/enterprise/orgs/switch` (`SwitchOrgRequest`) requiring `organization:view` and returning HTTP `403` on unauthorized, suspended, or revoked memberships.

## 2. Frontend Changes
- **`frontend/src/services/api.ts`:**
  - Removed `localStorage` token storage; replaced with in-memory token/org state backed by `sessionStorage` (`bastionx_session_token`, `bastionx_active_org`).
  - Updated `authHeaders()` to attach `X-Organization-ID` when an active organization is selected.
  - Updated `subscribeToTelemetry()` to pass `?token=...&org_id=...` for tenant-scoped WebSocket connections.
  - Added `switchOrganization()`, `createOrganization()`, `fetchOrganizationMembers()`, `addOrganizationMember()`, `logoutUser()`, and `onAuthChange()`.
- **`frontend/src/components/Sidebar.tsx`:**
  - Replaced the decorative `localhost` dropdown with an accessible, keyboard-navigable Workspace Selector listing active organizations, roles, loading/empty/error states, and current `username · ROLE` indicator.
  - Wired `Workspace settings` to open `WorkspaceSettingsModal`.
- **`frontend/src/components/WorkspaceSettingsModal.tsx`:**
  - Added accessible Settings modal displaying active organization info, current membership/role/permissions, member roster (`members:view`), permission-aware **Create Organization** (`organization:manage`) and **Save Member** (`members:manage`) forms, and explicit unavailable-controls notices for unimplemented backend settings.
- **`frontend/src/App.tsx`:**
  - Wired `loadWorkspaceContext()`, `handleSelectOrganization()` (clearing previous tenant selections, incrementing `tenantEpoch` to remount tenant-scoped views cleanly, reconnecting WebSocket telemetry, and preserving prior valid state on switch failure), and gated `fetchPlatformOverview()` on `getAuthToken()`.
