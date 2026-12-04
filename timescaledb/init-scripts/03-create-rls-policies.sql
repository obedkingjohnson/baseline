-- =============================================================================
-- 03-create-rls-policies.sql
-- Baseline  -  Row-Level Security (RLS) Infrastructure
-- =============================================================================
-- Establishes tenant isolation using session variables.
-- All tenant-aware tables enforce: tenant_id = get_current_tenant_id()
-- =============================================================================

\set ON_ERROR_STOP on
\c baseline_metadata;

-- ---------------------------------------------------------------------------
-- Enable Row-Level Security at the database level
-- ---------------------------------------------------------------------------
ALTER DATABASE baseline_metadata SET row_security = on;

-- ---------------------------------------------------------------------------
-- Core Function: get_current_tenant_id()
-- Extracts tenant UUID from the session variable 'app.current_tenant'.
-- Set by the application on each connection: 
--   SET app.current_tenant = '<tenant-uuid>';
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.get_current_tenant_id()
RETURNS UUID
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
AS $$
DECLARE
    tenant_id TEXT;
BEGIN
    -- Get tenant ID from session variable
    tenant_id := current_setting('app.current_tenant', true);
    
    -- Return NULL if not set (superuser queries can see all rows)
    IF tenant_id IS NULL OR tenant_id = '' THEN
        RETURN NULL;
    END IF;
    
    RETURN tenant_id::UUID;
EXCEPTION
    WHEN invalid_text_representation THEN
        RAISE WARNING 'Invalid tenant_id format in session variable: %', tenant_id;
        RETURN NULL;
END;
$$;

COMMENT ON FUNCTION public.get_current_tenant_id() IS 
    'Extracts the current tenant UUID from the app.current_tenant session variable';

-- Grant execute to all (session variable controlled)
GRANT EXECUTE ON FUNCTION public.get_current_tenant_id() TO PUBLIC;

-- ---------------------------------------------------------------------------
-- Helper Function: enforce_tenant_isolation()
-- Generic RLS check for tables with a direct tenant_id column.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.enforce_tenant_isolation()
RETURNS BOOLEAN
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
AS $$
DECLARE
    current_tenant UUID;
BEGIN
    current_tenant := public.get_current_tenant_id();
    
    -- If no tenant is set (e.g., platform admin), allow all rows
    IF current_tenant IS NULL THEN
        RETURN TRUE;
    END IF;
    
    -- Match the tenant_id column against the current tenant
    -- This is used with USING clause in RLS policies
    RETURN (tenant_id = current_tenant);
END;
$$;

COMMENT ON FUNCTION public.enforce_tenant_isolation() IS 
    'RLS predicate for tables with a direct tenant_id column';

GRANT EXECUTE ON FUNCTION public.enforce_tenant_isolation() TO PUBLIC;

-- ---------------------------------------------------------------------------
-- Helper Function: enforce_client_isolation()
-- RLS check for tables that reference client_id (indirect tenant isolation).
-- Used by business_units, assets, health_rules, etc.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.enforce_client_isolation(client_uuid UUID)
RETURNS BOOLEAN
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
AS $$
DECLARE
    current_tenant UUID;
BEGIN
    current_tenant := public.get_current_tenant_id();
    
    -- If no tenant is set, allow all rows
    IF current_tenant IS NULL THEN
        RETURN TRUE;
    END IF;
    
    -- Match the provided client_id against the current tenant
    RETURN (client_uuid = current_tenant);
END;
$$;

COMMENT ON FUNCTION public.enforce_client_isolation(UUID) IS 
    'RLS predicate for tables with client_id as the tenant boundary';

GRANT EXECUTE ON FUNCTION public.enforce_client_isolation(UUID) TO PUBLIC;

-- ---------------------------------------------------------------------------
-- Helper Function: is_platform_admin()
-- Checks if the current session belongs to a platform admin.
-- Platform admins bypass RLS restrictions.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.is_platform_admin()
RETURNS BOOLEAN
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
AS $$
DECLARE
    user_role TEXT;
BEGIN
    user_role := current_setting('app.current_role', true);
    IF user_role IS NULL OR user_role = '' THEN
        RETURN FALSE;
    END IF;
    RETURN (user_role = 'platform_admin');
END;
$$;

COMMENT ON FUNCTION public.is_platform_admin() IS 
    'Returns TRUE if the current session role is platform_admin';

GRANT EXECUTE ON FUNCTION public.is_platform_admin() TO PUBLIC;

-- ---------------------------------------------------------------------------
-- Combined RLS Policy Function
-- Returns TRUE if either: no tenant set (bypass) OR tenant matches
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.rls_tenant_match(tenant_uuid UUID)
RETURNS BOOLEAN
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
AS $$
DECLARE
    current_tenant UUID;
BEGIN
    current_tenant := public.get_current_tenant_id();
    
    -- No tenant set = bypass RLS (for admin/migration operations)
    IF current_tenant IS NULL THEN
        RETURN TRUE;
    END IF;
    
    -- Enforce tenant match
    RETURN (tenant_uuid = current_tenant);
END;
$$;

COMMENT ON FUNCTION public.rls_tenant_match(UUID) IS 
    'Combined RLS check: returns TRUE if tenant matches or no tenant is set';

GRANT EXECUTE ON FUNCTION public.rls_tenant_match(UUID) TO PUBLIC;

-- ---------------------------------------------------------------------------
-- Create template policy function for user-scoped tables
-- (users table: tenant is determined by client_id column)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.rls_user_tenant_match(user_client_id UUID)
RETURNS BOOLEAN
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
AS $$
DECLARE
    current_tenant UUID;
BEGIN
    current_tenant := public.get_current_tenant_id();
    
    -- No tenant set = bypass RLS
    IF current_tenant IS NULL THEN
        RETURN TRUE;
    END IF;
    
    -- Match user's client_id against current tenant
    RETURN (user_client_id = current_tenant);
END;
$$;

COMMENT ON FUNCTION public.rls_user_tenant_match(UUID) IS 
    'RLS predicate for users table (tenant via client_id)';

GRANT EXECUTE ON FUNCTION public.rls_user_tenant_match(UUID) TO PUBLIC;

-- ---------------------------------------------------------------------------
-- Session configuration helper
-- Convenience function to set tenant context in one call
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.set_tenant_context(
    p_tenant_id UUID,
    p_role TEXT DEFAULT NULL
)
RETURNS VOID
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
BEGIN
    PERFORM set_config('app.current_tenant', p_tenant_id::TEXT, FALSE);
    
    IF p_role IS NOT NULL THEN
        PERFORM set_config('app.current_role', p_role, FALSE);
    END IF;
END;
$$;

COMMENT ON FUNCTION public.set_tenant_context(UUID, TEXT) IS 
    'Sets the tenant context for the current session (tenant_id + optional role)';

GRANT EXECUTE ON FUNCTION public.set_tenant_context(UUID, TEXT) TO PUBLIC;

SELECT 'Row-Level Security infrastructure created successfully' AS status;
