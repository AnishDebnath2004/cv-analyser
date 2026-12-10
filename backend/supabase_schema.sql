-- ==============================================================
-- PathFinder AI - Supabase PostgreSQL Database Schema
-- ==============================================================
-- Paste and run this script in your Supabase Project's SQL Editor
-- (https://supabase.com/dashboard/project/_/sql)
-- ==============================================================

-- 1. Create Public User Profiles Table linked to auth.users
create table if not exists public.profiles (
  id uuid references auth.users on delete cascade primary key,
  full_name text not null,
  email text unique not null,
  avatar_url text,
  headline text,
  mfa_enabled boolean default false not null,
  updated_at timestamp with time zone default timezone('utc'::text, now()) not null,
  created_at timestamp with time zone default timezone('utc'::text, now()) not null
);

-- 2. Automatically sync newly registered Supabase auth users to public.profiles
create or replace function public.handle_new_user()
returns trigger as $$
begin
  insert into public.profiles (id, full_name, email, created_at)
  values (
    new.id,
    coalesce(new.raw_user_meta_data->>'full_name', split_part(new.email, '@', 1)),
    new.email,
    new.created_at
  )
  on conflict (id) do update
  set full_name = excluded.full_name,
      email = excluded.email;
  return new;
end;
$$ language plpgsql security definer;

-- Trigger the function on every new auth signup
drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute procedure public.handle_new_user();

-- 3. Create CV Evaluations Table to store candidate analysis history
create table if not exists public.cv_evaluations (
  id uuid default gen_random_uuid() primary key,
  user_id uuid references auth.users on delete cascade not null,
  candidate_name text,
  top_match_title text,
  top_match_score double precision,
  primary_domain text,
  total_skills integer default 0,
  verified_skills jsonb default '[]'::jsonb,
  critical_skill_gaps jsonb default '[]'::jsonb,
  executive_strengths jsonb default '[]'::jsonb,
  career_pathways jsonb default '[]'::jsonb,
  resume_optimization_tips jsonb default '[]'::jsonb,
  evaluation_data jsonb not null,
  created_at timestamp with time zone default timezone('utc'::text, now()) not null
);

-- 4. Server-side Auth Security & Rate Limiting Tables (Service Role ONLY; RLS enabled with no public policies)
create table if not exists public.user_mfa_secrets (
  email text primary key,
  user_id text,
  mfa_enabled boolean default false not null,
  mfa_secret_enc text,
  last_totp_step bigint,
  updated_at timestamp with time zone default timezone('utc'::text, now()) not null
);

create table if not exists public.guest_quotas (
  client_ip text primary key,
  used integer default 0 not null,
  updated_at timestamp with time zone default timezone('utc'::text, now()) not null
);

create table if not exists public.rate_limit_hits (
  id bigserial primary key,
  rate_key text not null,
  ts double precision not null
);
create index if not exists idx_rl_key_ts on public.rate_limit_hits(rate_key, ts);

create table if not exists public.revoked_tokens (
  jti text primary key,
  expires_at double precision not null
);

create table if not exists public.password_resets (
  email text primary key,
  reset_at double precision not null
);

create table if not exists public.mfa_attempts (
  jti text primary key,
  attempts integer default 0 not null,
  expires_at double precision not null
);

-- 5. Enable Row Level Security (RLS) on all tables
alter table public.profiles enable row level security;
alter table public.cv_evaluations enable row level security;
alter table public.user_mfa_secrets enable row level security;
alter table public.guest_quotas enable row level security;
alter table public.rate_limit_hits enable row level security;
alter table public.revoked_tokens enable row level security;
alter table public.password_resets enable row level security;
alter table public.mfa_attempts enable row level security;

-- 6. RLS Security Policies
-- Profiles:
drop policy if exists "Profiles are viewable by owner" on public.profiles;
create policy "Profiles are viewable by owner"
  on public.profiles for select
  using (auth.uid() = id);

drop policy if exists "Users can update own profile" on public.profiles;
create policy "Users can update own profile"
  on public.profiles for update
  using (auth.uid() = id);

-- CV Evaluations:
drop policy if exists "Users can view own CV evaluations" on public.cv_evaluations;
create policy "Users can view own CV evaluations"
  on public.cv_evaluations for select
  using (auth.uid() = user_id);

drop policy if exists "Users can insert own CV evaluations" on public.cv_evaluations;
create policy "Users can insert own CV evaluations"
  on public.cv_evaluations for insert
  with check (auth.uid() = user_id);

drop policy if exists "Users can delete own CV evaluations" on public.cv_evaluations;
create policy "Users can delete own CV evaluations"
  on public.cv_evaluations for delete
  using (auth.uid() = user_id);

-- 7. Remove legacy insecure auto-confirm trigger if previously installed
-- Email verification is controlled via Supabase Authentication -> Providers -> Email.
drop trigger if exists on_auth_user_auto_confirm on auth.users;
drop function if exists public.auto_confirm_new_users();

-- 8. Atomic Global Security RPCs (callable strictly via SUPABASE_SERVICE_ROLE_KEY)
create or replace function public.check_and_record_rate_limit(
  p_key text,
  p_max integer,
  p_window integer
)
returns table(allowed boolean, remaining integer, retry_after integer)
language plpgsql
security definer
set search_path = public
as $$
declare
  v_now double precision := extract(epoch from now());
  v_cutoff double precision := v_now - p_window;
  v_count integer;
  v_oldest double precision;
begin
  perform pg_advisory_xact_lock(hashtext(p_key));

  delete from public.rate_limit_hits
  where rate_key = p_key and ts <= v_cutoff;

  select count(*)::integer, min(ts)
  into v_count, v_oldest
  from public.rate_limit_hits
  where rate_key = p_key;

  if v_count >= p_max then
    return query select
      false,
      0,
      greatest(1, ceil(p_window - (v_now - v_oldest))::integer);
    return;
  end if;

  insert into public.rate_limit_hits(rate_key, ts)
  values (p_key, v_now);

  return query select
    true,
    greatest(0, p_max - (v_count + 1)),
    0;
end;
$$;

create or replace function public.increment_guest_quota(p_ip text)
returns integer
language plpgsql
security definer
set search_path = public
as $$
declare
  v_used integer;
begin
  insert into public.guest_quotas(client_ip, used, updated_at)
  values (p_ip, 1, now())
  on conflict (client_ip) do update
    set used = public.guest_quotas.used + 1,
        updated_at = now()
  returning used into v_used;
  return v_used;
end;
$$;

create or replace function public.increment_mfa_attempt(
  p_jti text,
  p_exp double precision,
  p_max integer default 5
)
returns table(attempts integer, locked boolean)
language plpgsql
security definer
set search_path = public
as $$
declare
  v_now double precision := extract(epoch from now());
  v_attempts integer;
begin
  delete from public.mfa_attempts where expires_at < v_now;

  insert into public.mfa_attempts(jti, attempts, expires_at)
  values (p_jti, 1, p_exp)
  on conflict (jti) do update
    set attempts = public.mfa_attempts.attempts + 1,
        expires_at = greatest(public.mfa_attempts.expires_at, excluded.expires_at)
  returning public.mfa_attempts.attempts into v_attempts;

  return query select v_attempts, (v_attempts >= p_max);
end;
$$;

revoke all on function public.check_and_record_rate_limit(text, integer, integer) from public, anon, authenticated;
grant execute on function public.check_and_record_rate_limit(text, integer, integer) to service_role;

revoke all on function public.increment_guest_quota(text) from public, anon, authenticated;
grant execute on function public.increment_guest_quota(text) to service_role;

revoke all on function public.increment_mfa_attempt(text, double precision, integer) from public, anon, authenticated;
grant execute on function public.increment_mfa_attempt(text, double precision, integer) to service_role;

-- 9. Self-service Account Deletion RPC (deletes own evaluations, profile, MFA state, and auth user)
create or replace function public.delete_own_account()
returns void
language plpgsql
security definer
set search_path = public, auth
as $$
declare
  v_uid uuid := auth.uid();
  v_email text;
begin
  if v_uid is null then
    raise exception 'Not authenticated';
  end if;

  select email into v_email from auth.users where id = v_uid;

  delete from public.cv_evaluations where user_id = v_uid;
  delete from public.profiles where id = v_uid;
  if v_email is not null then
    delete from public.user_mfa_secrets where email = lower(v_email);
    delete from public.password_resets where email = lower(v_email);
  end if;
  delete from auth.users where id = v_uid;
end;
$$;

revoke all on function public.delete_own_account() from public, anon;
grant execute on function public.delete_own_account() to authenticated;


