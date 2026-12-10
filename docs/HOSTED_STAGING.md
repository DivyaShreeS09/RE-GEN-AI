# Hosted staging on free tiers

A zero-cost demonstration deployment: a Vercel static site, one Render free web service and a Supabase free project
(PostgreSQL and Auth). It is a staging environment for evaluation with synthetic data. It is not a monitored production
service, and nothing here is operational evidence.

## Topology

| Part | Where | Notes |
| --- | --- | --- |
| Web app | Vercel, root `frontend` | Public. Only `VITE_*` values that are not secret. |
| API | Render free web service, root `backend` | One uvicorn process; sleeps after about 15 minutes idle, so the first request is slow. |
| Database | Supabase free PostgreSQL, session pooler | Free projects pause after a week without activity and have no automatic backups. |
| Identity | Supabase Auth | Invite-only email sign-in link with PKCE. ES256 tokens. |

## Database

1. `python -m core.schema` creates revision 8 as the owner role (run locally with `DATABASE_URL` set; never commit it). Take a
   logical backup first and rehearse the migration on a restored copy (see Organization onboarding).
2. `backend/scripts/supabase_lockdown.sql` (idempotent, run again after any later revision) removes every grant for the
   Supabase Data API roles, enables row level security on every application table and creates the `regen_app` role,
   which has data access only. The API runs as `regen_app`; the owner role is used only for migrations.
3. Use the **session pooler** host (port 5432, user `regen_app.<project-ref>`) with `?sslmode=require`. Render's network
   is IPv4 only, so the direct database host does not work. Keep `REGEN_DB_POOL_SIZE` small (3) because the free
   pooler allows few connections.

## Identity

Supabase signs access tokens with ES256. The backend verifies them only against the pinned public key
`backend/deploy/supabase-es256-public.pem`, plus issuer `https://<ref>.supabase.co/auth/v1` and audience `authenticated`.
If the signing key is rotated in Supabase, replace that file from `/auth/v1/.well-known/jwks.json` and redeploy; until then
every sign-in is refused (fail closed).

Permissions come only from `app_metadata`, which users cannot edit: `tenant_id`, `regen_role` (`viewer`, `staff`, `admin`)
and `regen_sites` (a list of site ids, or `"*"` for the whole organization). Public sign-up is disabled. To grant access:

1. Supabase dashboard, Authentication, Users, **Invite user** (or Add user).
2. SQL editor:
   ```sql
   update auth.users
   set raw_app_meta_data = raw_app_meta_data || '{"tenant_id":"<organization-id>","regen_role":"admin","regen_sites":"*"}'
   where email = '<member email>';
   ```
   An account without these claims signs in but is refused by the API. To remove access, delete the user and add an entry
   through `/v1/access-revocations`, which takes effect before the token expires.

Supabase's built-in email service only delivers to project team members and is limited to a few messages an hour, so
invite addresses that belong to the Supabase organization, or configure your own SMTP in Supabase.

## Organization onboarding (schema revision 8)

People create their own organization instead of being invited. The database is the only authority for who belongs to which
organization: `organizations`, `org_members` and `platform_settings` (revision 8). Nothing in a token or in user-editable
metadata grants access.

**How a token gets its organization.** A Supabase *custom access token hook* (`public.regen_access_token_hook`, installed by
`backend/scripts/supabase_onboarding_hook.sql`) runs each time Supabase issues or refreshes an access token. It deletes any
`tenant_id`/`regen_role`/`regen_sites` already in `app_metadata`, writes the caller's active membership from `org_members`, adds
`regen_source = "membership"` and sets `regen_email_verified` from `auth.users.email_confirmed_at`. On any error it returns the token
with no organization claims. The API still verifies the signature against the pinned key, exactly as before.

**Flow.** Facility Operations offers *Create an organization* and *Sign in to an existing organization*. Creating asks for an email
(`create_user: true` link), and only after the link is opened (verified email) does `POST /v1/organizations` create the organization,
its first administrator and an audit row in one transaction. The browser then refreshes the session (the refresh token stays in
memory only) so the next token carries the membership. A person who is verified but has no organization reaches no facility route.
One organization per account is a database unique constraint; the organization count is checked under an advisory lock, so concurrent
registrations cannot pass the cap.

**Settings (Render environment).**

| Variable | Meaning |
|---|---|
| `REGEN_SELF_SERVE_ORGS` | `1` allows registration. Unset or anything else: closed. |
| `REGEN_MAX_ORGANIZATIONS` | Organization cap, default 25 (organizations, not facilities). |
| `REGEN_MEMBERSHIP_SOURCE` | `database`: refuse any token the hook did not mint and re-check the membership row on requests (revocation within seconds). Set only after the hook is enabled and a token with `regen_source` was seen. |
| `REGEN_ORG_CREATES_PER_MIN` | Per-address limit on registrations, default 5 (plus 3/min per account). |

**Kill switch, real behaviour.** `python -m core.onboarding registration closed` (run with the owner `DATABASE_URL`) writes the
`registration` setting; the API reads it on every request, so registration stops immediately with no deploy or restart, and
`... registration open` re-opens it. Changing `REGEN_SELF_SERVE_ORGS` in Render does need a restart. Closing registration never
affects existing organizations. Other operator commands: `status`, `adopt-owner --subject <id> --name <n> [--tenant <t>]` (gives an
account that already owns records a membership; idempotent), `revoke --subject <id>` / `restore --subject <id>` (membership).
There is no public administration endpoint.

**One-time Supabase dashboard settings** (needed because they live in project configuration, not in the database):
1. Authentication, Hooks, *Custom Access Token*: Postgres function `public.regen_access_token_hook`.
2. Authentication, Sign In / Providers: allow new users to sign up (keep *Confirm email* on). An account without a membership can do
   nothing but create an organization.
3. Authentication, SMTP: a custom SMTP provider on a free tier. The built-in mailer only delivers to project team members, so strangers
   would never receive the verification link. Credentials stay in Supabase; none are committed.

**Migration procedure.** (1) logical backup of every table (`COPY ... CSV` inside one read-only repeatable-read transaction) with a
checksummed manifest; (2) restore it into a scratch PostgreSQL and compare row counts; (3) run `python -m core.schema` against that
restored copy; (4) run it against production, then `supabase_onboarding_hook.sql`; (5) deploy the matching backend. Restore with
`COPY ... FROM` into a revision 7 schema; revision 8 only adds tables, so no existing record changes.

## Workers

`REGEN_WORKERS=manual`. There is no background worker, so nothing watches a facility between visits. Evaluations,
reports and investigations run when a signed-in member asks for them ("Evaluate now", report requests, "Run
investigation"), and the Operations page says so. Never describe this deployment as continuous monitoring.

## Render configuration

`REGEN_ENV=production`, `DATABASE_URL` (secret, set in the dashboard only), `REGEN_AUTH_ISSUER`, `REGEN_AUTH_AUDIENCE`,
`REGEN_AUTH_CERT_FILE=/opt/render/project/src/backend/deploy/supabase-es256-public.pem`, `ALLOWED_ORIGINS` (the exact Vercel
origin), `REGEN_WORKERS=manual`, `REGEN_AI_PROVIDER=offline`, `REGEN_DB_POOL_SIZE=3`, `REGEN_DB_MAX_OVERFLOW=2`.
`GEMINI_API_KEY` stays unused while the provider is `offline`.

## Vercel configuration

`VITE_API_URL` (the Render URL), `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` (both public by design). Do not
put a service-role or secret key in any `VITE_*` variable. The email link returns to the site root, which is the single
allowed redirect URL in Supabase.

## Rollback

Revert the merge commit on `main` (a normal commit, no history rewrite). Render and Vercel redeploy; Vercel can also
promote a previous deployment. The older backend image does not know the revision 7 or 8 tables, which is harmless, except that
it refuses to start while the schema revision is newer than it expects: roll the database back from the backup first. For
data, Supabase free has no backups, so export with `pg_dump` before any risky change.
