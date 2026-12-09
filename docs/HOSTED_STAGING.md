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

1. `python -m core.schema` creates revision 7 as the owner role (run locally with `DATABASE_URL` set; never commit it).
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
promote a previous deployment. The older backend image does not know the revision 7 tables, which is harmless. For
data, Supabase free has no backups, so export with `pg_dump` before any risky change.
