-- Live broadcast announcements from teacher monitor to running student exam screens.
-- Adds announcement columns to public.exams, the DEC-041 owner-scoped RPC
-- public.broadcast_exam_message, and updates public.session_heartbeat to return
-- the current exam announcement on every heartbeat.
--
-- Status: APPLIED LIVE 2026-12-10 (ledger version 20261210045234, name exam_broadcast),
-- verified rolled-back via supabase/tests/exam_broadcast_test.sql, and `results` v7 deployed ACTIVE.

alter table public.exams
  add column if not exists announcement text,
  add column if not exists announcement_at timestamptz;

create or replace function public.broadcast_exam_message(
  p_exam_id uuid,
  p_message text,
  p_actor uuid
) returns jsonb language plpgsql security definer set search_path = public, pg_temp as $$
declare
  v_msg text := nullif(btrim(coalesce(p_message, '')), '');
  v_at timestamptz;
begin
  if v_msg is not null and char_length(v_msg) > 500 then
    raise exception 'That broadcast message is too long (500 characters at most).'
      using hint = 'validation';
  end if;

  if not exists (
    select 1 from public.exams e2
     where e2.id = p_exam_id
       and (public._is_staff_admin(p_actor) or e2.created_by = p_actor)
  ) then
    raise exception 'That exam was not found.' using hint = 'validation';
  end if;

  update public.exams
     set announcement = v_msg,
         announcement_at = case when v_msg is null then null else now() end,
         updated_at = now()
   where id = p_exam_id
   returning announcement_at into v_at;

  perform public.write_audit(
    p_actor,
    'exam.broadcast',
    'exam',
    p_exam_id::text,
    jsonb_build_object('message', v_msg, 'cleared', v_msg is null)
  );

  return jsonb_build_object(
    'saved', true,
    'message', coalesce(v_msg, ''),
    'announcement_at', v_at
  );
end $$;

create or replace function public.session_heartbeat(p_id uuid)
returns jsonb language plpgsql security definer set search_path = public as $$
declare
  s public.exam_sessions%rowtype;
  v_announcement text;
begin
  select * into s from public.exam_sessions where id = p_id;
  if not found then
    raise exception 'This test session was not found. Please join again.' using hint = 'validation';
  end if;
  if s.status in ('in_progress', 'reopened') and now() > s.ends_at + interval '2 minutes' then
    perform public._session_grade(s.id, 'auto_submitted');
    select * into s from public.exam_sessions where id = p_id;
  elsif s.status in ('in_progress', 'reopened') then
    update public.exam_sessions set last_heartbeat_at = now() where id = p_id;
  end if;

  select e.announcement into v_announcement
    from public.exams e
   where e.id = s.exam_id;

  return jsonb_build_object(
    'status', s.status,
    'server_time', now(),
    'ends_at', s.ends_at,
    'remaining_seconds', greatest(0, floor(extract(epoch from (s.ends_at - now())))::int),
    'tab_switch_count', s.tab_switch_count,
    'announcement', coalesce(v_announcement, '')
  );
end $$;

revoke execute on function public.broadcast_exam_message(uuid, text, uuid) from public, anon, authenticated;
grant execute on function public.broadcast_exam_message(uuid, text, uuid) to service_role;

revoke execute on function public.session_heartbeat(uuid) from public, anon, authenticated;
grant execute on function public.session_heartbeat(uuid) to service_role;
