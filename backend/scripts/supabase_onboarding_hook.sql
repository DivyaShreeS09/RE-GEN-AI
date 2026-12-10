-- Run after `python -m core.schema` (schema revision 8), as the project owner role. Safe to run repeatedly.
--
-- Supabase custom access token hook. Whenever Supabase Auth issues or refreshes an access token it calls this function; the function
-- makes the DATABASE the authority for organization membership:
--   * every tenant claim already in app_metadata is removed first, so no stored or edited metadata can grant access;
--   * the caller's active membership (public.org_members) is then written into app_metadata (tenant_id, regen_role, regen_sites)
--     together with regen_source = 'membership', which the API requires when REGEN_MEMBERSHIP_SOURCE=database;
--   * regen_email_verified is derived from auth.users.email_confirmed_at.
-- Any error returns the token with no organization claims at all (fail closed), never an unchanged or partial grant.
--
-- After running this file, enable it once in the Supabase dashboard:
--   Authentication -> Hooks -> Custom Access Token -> Postgres function -> public.regen_access_token_hook

CREATE OR REPLACE FUNCTION public.regen_access_token_hook(event jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    claims   jsonb := event -> 'claims';
    meta     jsonb := coalesce(claims -> 'app_metadata', '{}'::jsonb) - 'tenant_id' - 'regen_role' - 'regen_sites' - 'regen_source' - 'regen_email_verified';
    uid      uuid  := (event ->> 'user_id')::uuid;
    verified boolean;
    m        record;
BEGIN
    SELECT (u.email_confirmed_at IS NOT NULL) INTO verified FROM auth.users u WHERE u.id = uid;
    meta := meta || jsonb_build_object('regen_email_verified', coalesce(verified, false));
    SELECT o.id AS org_id, mem.role AS role, mem.sites AS sites INTO m
      FROM public.org_members mem JOIN public.organizations o ON o.id = mem.org_id
     WHERE mem.subject = uid::text AND mem.revoked_at IS NULL AND o.status = 'active'
     ORDER BY mem.created_at LIMIT 1;
    IF FOUND THEN
        meta := meta || jsonb_build_object('tenant_id', m.org_id, 'regen_role', m.role, 'regen_sites', m.sites::jsonb, 'regen_source', 'membership');
    END IF;
    RETURN jsonb_set(event, '{claims,app_metadata}', meta);
EXCEPTION WHEN OTHERS THEN
    RETURN jsonb_set(event, '{claims,app_metadata}',
        coalesce(event -> 'claims' -> 'app_metadata', '{}'::jsonb) - 'tenant_id' - 'regen_role' - 'regen_sites' - 'regen_source' - 'regen_email_verified');
END
$$;

REVOKE ALL ON FUNCTION public.regen_access_token_hook(jsonb) FROM PUBLIC;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'supabase_auth_admin') THEN
        GRANT USAGE ON SCHEMA public TO supabase_auth_admin;
        GRANT EXECUTE ON FUNCTION public.regen_access_token_hook(jsonb) TO supabase_auth_admin;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.regen_access_token_hook(jsonb) FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON FUNCTION public.regen_access_token_hook(jsonb) FROM authenticated;
    END IF;
END
$$;

-- The three new tables follow the same lockdown as every other application table: row level security on, no Data API role can
-- read them, and only the API's own data role (regen_app) has access.
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['organizations', 'org_members', 'platform_settings'] LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN EXECUTE format('REVOKE ALL ON public.%I FROM anon', t); END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN EXECUTE format('REVOKE ALL ON public.%I FROM authenticated', t); END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'regen_app') THEN
            EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON public.%I TO regen_app', t);
            EXECUTE format('DROP POLICY IF EXISTS regen_app_only ON public.%I', t);
            EXECUTE format('CREATE POLICY regen_app_only ON public.%I FOR ALL TO regen_app USING (true) WITH CHECK (true)', t);
        END IF;
    END LOOP;
END
$$;
