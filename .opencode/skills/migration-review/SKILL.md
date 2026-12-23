---
name: Migration Review
description: Review a database/schema migration and its access rules before any remote push.
---

# Migration Review

Use for any change under a migrations/schema directory or any RLS/permission,
table or RPC change.

Checklist:

1. Filename follows the existing ordering and does not collide with an applied
   migration.
2. New tables have access controls/RLS enabled and explicit policies. Reason
   through anon/authenticated/owner/admin access, or add SQL tests.
3. New RPC/functions are security-definer only when necessary, have a fixed
   search_path, and enforce authorization checks.
4. Constraints, indexes, triggers and grants are intentional; avoid breaking
   existing API/query embeds and selects.
5. No destructive migration (`drop table/column`) without explicit owner
   approval and a backup/rollback plan.
6. No secrets, service-role keys or personal data in migrations.
7. Run only local checks/lint that the project supports. **Never run a remote
   migration/db push from an agent; the owner must review the migration diff
   and approve it.**

Report the diff, risks, and the exact remote command the owner should run
manually.
