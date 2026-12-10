-- Rolled-back SQL test for 20261007000000_exam_broadcast.sql.
-- Run as one database/query request; ends with a deliberate exception so nothing persists.

do $$
declare
  v_admin uuid;
  v_teacher_a uuid;
  v_teacher_b uuid;
  v_exam uuid;
  v_session uuid;
  v_res jsonb;
  v_hb jsonb;
  v_err text;
  v_hint text;
  v_audit int;
begin
  -- Find an active admin and create two synthetic teachers inside this rolled-back transaction.
  select id into v_admin from public.profiles where role = 'admin' and is_active limit 1;
  if v_admin is null then
    raise exception 'TEST SETUP FAILED: need an active admin profile';
  end if;

  v_teacher_a := gen_random_uuid();
  v_teacher_b := gen_random_uuid();
  insert into auth.users (id, aud, role, email, raw_app_meta_data, raw_user_meta_data, created_at, updated_at)
  values
    (v_teacher_a, 'authenticated', 'authenticated', 'bcast-a-' || v_teacher_a::text || '@example.test', '{}', '{}', now(), now()),
    (v_teacher_b, 'authenticated', 'authenticated', 'bcast-b-' || v_teacher_b::text || '@example.test', '{}', '{}', now(), now());
  insert into public.profiles (id, full_name, role, is_active)
  values
    (v_teacher_a, 'Broadcast Teacher A', 'teacher', true),
    (v_teacher_b, 'Broadcast Teacher B', 'teacher', true);

  insert into public.exams (title, access_code, status, availability_mode, selection_mode, duration_minutes, created_by)
  values ('Broadcast Test Exam', 'BCAST1', 'open', 'manual', 'manual', 30, v_teacher_a)
  returning id into v_exam;

  insert into public.exam_sessions (
    exam_id, student_name, student_class, status, started_at, ends_at, questions_snapshot, answer_key
  ) values (
    v_exam, 'Siti', 'X IPA 1', 'in_progress', now(), now() + interval '30 minutes', '[]'::jsonb, '[]'::jsonb
  ) returning id into v_session;

  -- 1. Initially heartbeat returns empty announcement
  v_hb := public.session_heartbeat(v_session);
  if v_hb->>'announcement' <> '' then
    raise exception 'ASSERT FAILED: expected empty announcement initially, got %', v_hb->>'announcement';
  end if;

  -- 2. Owner broadcasts a message
  v_res := public.broadcast_exam_message(v_exam, '  10 minutes remaining!  ', v_teacher_a);
  if (v_res->>'saved')::boolean is not true or v_res->>'message' <> '10 minutes remaining!' or v_res->>'announcement_at' is null then
    raise exception 'ASSERT FAILED: unexpected broadcast response %', v_res;
  end if;

  -- 3. Heartbeat reflects the broadcast
  v_hb := public.session_heartbeat(v_session);
  if v_hb->>'announcement' <> '10 minutes remaining!' then
    raise exception 'ASSERT FAILED: heartbeat announcement mismatch %', v_hb;
  end if;

  -- 4. Audit entry recorded
  select count(*) into v_audit from public.audit_logs
   where actor_id = v_teacher_a and action = 'exam.broadcast' and entity_id = v_exam::text;
  if v_audit <> 1 then
    raise exception 'ASSERT FAILED: expected 1 audit entry, got %', v_audit;
  end if;

  -- 5. Foreign teacher refused (DEC-041)
  begin
    perform public.broadcast_exam_message(v_exam, 'Hijack', v_teacher_b);
    raise exception 'ASSERT FAILED: foreign teacher should have been refused';
  exception when others then
    get stacked diagnostics v_err = message_text, v_hint = pg_exception_hint;
    if v_err <> 'That exam was not found.' or v_hint <> 'validation' then
      raise exception 'ASSERT FAILED: wrong foreign teacher error: % (hint=%)', v_err, v_hint;
    end if;
  end;

  -- 6. Null actor refused (fail closed)
  begin
    perform public.broadcast_exam_message(v_exam, 'Null actor', null);
    raise exception 'ASSERT FAILED: null actor should have been refused';
  exception when others then
    get stacked diagnostics v_err = message_text, v_hint = pg_exception_hint;
    if v_err <> 'That exam was not found.' or v_hint <> 'validation' then
      raise exception 'ASSERT FAILED: wrong null actor error: % (hint=%)', v_err, v_hint;
    end if;
  end;

  -- 7. Overlong message (> 500 chars) refused
  begin
    perform public.broadcast_exam_message(v_exam, repeat('x', 501), v_teacher_a);
    raise exception 'ASSERT FAILED: overlong message should have been refused';
  exception when others then
    get stacked diagnostics v_err = message_text, v_hint = pg_exception_hint;
    if v_hint <> 'validation' then
      raise exception 'ASSERT FAILED: overlong message must have validation hint, got %', v_hint;
    end if;
  end;

  -- 8. Admin can update any teacher's exam announcement, and clearing works
  v_res := public.broadcast_exam_message(v_exam, 'Admin update', v_admin);
  if v_res->>'message' <> 'Admin update' then
    raise exception 'ASSERT FAILED: admin update failed %', v_res;
  end if;

  v_res := public.broadcast_exam_message(v_exam, '   ', v_teacher_a);
  if v_res->>'message' <> '' or v_res->>'announcement_at' is not null then
    raise exception 'ASSERT FAILED: clearing announcement failed %', v_res;
  end if;

  v_hb := public.session_heartbeat(v_session);
  if v_hb->>'announcement' <> '' then
    raise exception 'ASSERT FAILED: heartbeat should be empty after clear, got %', v_hb;
  end if;

  -- 9. Function privileges locked down
  if has_function_privilege('anon', 'public.broadcast_exam_message(uuid, text, uuid)', 'execute')
     or has_function_privilege('authenticated', 'public.broadcast_exam_message(uuid, text, uuid)', 'execute') then
    raise exception 'ASSERT FAILED: broadcast_exam_message must not be executable by anon/authenticated';
  end if;
  if not has_function_privilege('service_role', 'public.broadcast_exam_message(uuid, text, uuid)', 'execute') then
    raise exception 'ASSERT FAILED: service_role must have execute on broadcast_exam_message';
  end if;

  raise exception 'EXAM BROADCAST TESTS PASSED (all rows rolled back)';
end $$;
