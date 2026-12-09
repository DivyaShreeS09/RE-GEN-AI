-- Hosted-staging hardening for a Supabase-hosted PostgreSQL database.
--
-- RE:GEN AI talks to PostgreSQL only through its own backend (SQLAlchemy). It never uses the
-- Supabase Data API, so no application table may be reachable by the API roles (anon,
-- authenticated, service_role), and the running backend needs data access only, not DDL.
--
-- Run once as the owning role (postgres) after `python -m core.schema`, and again after any later
-- schema revision that adds tables. It is idempotent. The application role's password is supplied
-- by the operator with `\set app_password ...` (psql) or by substituting the placeholder; it is
-- never stored in this file.
--
--   psql "$OWNER_DSN" -v app_password="$APP_PASSWORD" -f scripts/supabase_lockdown.sql

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'regen_app') THEN
        CREATE ROLE regen_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
    END IF;
END
$$;
ALTER ROLE regen_app WITH PASSWORD :'app_password' CONNECTION LIMIT 8;

-- The Data API roles get nothing in the application schema, now or for tables created later.
REVOKE ALL ON ALL TABLES    IN SCHEMA public FROM anon, authenticated, service_role;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon, authenticated, service_role;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM anon, authenticated, service_role;
REVOKE USAGE ON SCHEMA public FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public REVOKE ALL ON TABLES    FROM anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public REVOKE ALL ON SEQUENCES FROM anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM anon, authenticated, service_role;

-- The backend role: data access only. No DDL, no ownership.
GRANT CONNECT ON DATABASE postgres TO regen_app;
GRANT USAGE ON SCHEMA public TO regen_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO regen_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO regen_app;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO regen_app;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO regen_app;

-- Defence in depth: row level security on every application table, with one policy that admits
-- only the backend role. Even if a grant were added to an API role by mistake, it would see no rows.
DO $$
DECLARE t record;
BEGIN
    FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t.tablename);
        EXECUTE format('DROP POLICY IF EXISTS regen_app_only ON public.%I', t.tablename);
        EXECUTE format('CREATE POLICY regen_app_only ON public.%I FOR ALL TO regen_app USING (true) WITH CHECK (true)', t.tablename);
    END LOOP;
END
$$;
