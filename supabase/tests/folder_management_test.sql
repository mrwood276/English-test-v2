-- Rolled-back SQL test for folder management (create_topic, rename_topic, delete_topic,
-- list_questions uncategorized filter + counts, and DEC-041 teacher isolation).
-- Ends with RAISE EXCEPTION so nothing persists.

do $$
declare
  v_admin uuid;
  v_teacher uuid;
  v_f1 jsonb;
  v_f1_dup jsonb;
  v_f2 jsonb;
  v_q_admin uuid;
  v_q_teacher uuid;
  v_q_none uuid;
  v_renamed jsonb;
  v_deleted jsonb;
  v_list jsonb;
  v_shared_id uuid;
begin
  select id into v_admin from public.profiles where role = 'admin' and is_active limit 1;
  select id into v_teacher from public.profiles where role = 'teacher' and is_active limit 1;
  if v_admin is null then
    raise exception 'TEST SETUP FAILED: need at least one active admin profile';
  end if;

  -- 1. Create empty folder + case-insensitive idempotency
  v_f1 := public.create_topic('SQL Folder Alpha', v_admin);
  if (v_f1 ->> 'created')::boolean is not true or (v_f1 ->> 'name') <> 'SQL Folder Alpha' then
    raise exception 'create_topic failed: %', v_f1;
  end if;
  v_f1_dup := public.create_topic('  sql   folder alpha ', v_admin);
  if (v_f1_dup ->> 'created')::boolean is not false or (v_f1_dup ->> 'id') <> (v_f1 ->> 'id') then
    raise exception 'create_topic idempotency failed: %', v_f1_dup;
  end if;

  -- Reserved name rejected
  begin
    perform public.create_topic('__none__', v_admin);
    raise exception 'reserved folder name should have failed';
  exception when others then
    if sqlerrm not like '%reserved%' then raise; end if;
  end;

  -- 2. Save questions in Alpha + Uncategorized
  v_q_admin := public.save_question(null, jsonb_build_object(
    'type', 'true_false', 'difficulty', 'easy', 'topic', 'SQL Folder Alpha',
    'body', 'Admin folder test question 1', 'weight', 1,
    'options', jsonb_build_array(
      jsonb_build_object('body', 'True', 'is_correct', true),
      jsonb_build_object('body', 'False', 'is_correct', false)
    )
  ), v_admin);

  v_q_none := public.save_question(null, jsonb_build_object(
    'type', 'true_false', 'difficulty', 'easy', 'topic', '',
    'body', 'Admin uncategorized test question 1', 'weight', 1,
    'options', jsonb_build_array(
      jsonb_build_object('body', 'True', 'is_correct', true),
      jsonb_build_object('body', 'False', 'is_correct', false)
    )
  ), v_admin);

  -- 3. list_questions with topic = '__none__' returns uncategorized question and counts
  v_list := public.list_questions(jsonb_build_object('topic', '__none__', 'page_size', 100), v_admin);
  if (v_list ->> 'uncategorized_count')::int < 1 or (v_list ->> 'all_count')::int < 2 then
    raise exception 'list_questions counts failed: %', v_list;
  end if;
  if not exists (select 1 from jsonb_array_elements(v_list -> 'items') el where (el ->> 'id')::uuid = v_q_none) then
    raise exception 'uncategorized question missing from __none__ filter';
  end if;
  if exists (select 1 from jsonb_array_elements(v_list -> 'items') el where (el ->> 'id')::uuid = v_q_admin) then
    raise exception 'categorized question leaked into __none__ filter';
  end if;

  -- 4. Rename folder (simple rename + merge into existing)
  v_renamed := public.rename_topic((v_f1 ->> 'id')::uuid, 'SQL Folder Beta', v_admin);
  if (v_renamed ->> 'name') <> 'SQL Folder Beta' or (v_renamed ->> 'merged')::boolean is true then
    raise exception 'simple rename failed: %', v_renamed;
  end if;

  v_f2 := public.create_topic('SQL Folder Gamma', v_admin);
  v_renamed := public.rename_topic((v_f1 ->> 'id')::uuid, 'SQL Folder Gamma', v_admin);
  if (v_renamed ->> 'merged')::boolean is not true or (v_renamed ->> 'id') <> (v_f2 ->> 'id') then
    raise exception 'merge rename failed: %', v_renamed;
  end if;

  -- 5. DEC-041 teacher isolation when sharing a folder name
  if v_teacher is not null then
    v_shared_id := (v_f2 ->> 'id')::uuid;
    v_q_teacher := public.save_question(null, jsonb_build_object(
      'type', 'true_false', 'difficulty', 'easy', 'topic', 'SQL Folder Gamma',
      'body', 'Teacher shared folder test question', 'weight', 1,
      'options', jsonb_build_array(
        jsonb_build_object('body', 'True', 'is_correct', true),
        jsonb_build_object('body', 'False', 'is_correct', false)
      )
    ), v_teacher);

    -- Teacher renames shared folder -> scoped move only; admin question stays in Gamma
    v_renamed := public.rename_topic(v_shared_id, 'Teacher Private Delta', v_teacher);
    if (v_renamed ->> 'scoped')::boolean is not true or (v_renamed ->> 'moved')::int <> 1 then
      raise exception 'scoped teacher rename failed: %', v_renamed;
    end if;
    if (select topic_id from public.questions where id = v_q_admin) <> v_shared_id then
      raise exception 'admin question was unexpectedly moved by teacher rename';
    end if;

    -- Teacher deletes their own private folder -> uncategorizes question, deletes empty topic
    v_deleted := public.delete_topic((v_renamed ->> 'id')::uuid, v_teacher);
    if (v_deleted ->> 'uncategorized')::int <> 1 or (v_deleted ->> 'deleted')::boolean is not true then
      raise exception 'teacher delete own folder failed: %', v_deleted;
    end if;
    if (select topic_id from public.questions where id = v_q_teacher) is not null then
      raise exception 'teacher question was not uncategorized on folder delete';
    end if;
  end if;

  -- 6. Admin deletes folder -> question survives as uncategorized, folder row removed
  v_deleted := public.delete_topic((v_f2 ->> 'id')::uuid, v_admin);
  if (v_deleted ->> 'deleted')::boolean is not true or (v_deleted ->> 'uncategorized')::int < 1 then
    raise exception 'admin delete_topic failed: %', v_deleted;
  end if;
  if not exists (select 1 from public.questions where id = v_q_admin and topic_id is null) then
    raise exception 'question should survive as uncategorized after folder delete';
  end if;

  raise exception 'FOLDER MANAGEMENT TESTS PASSED (create, idempotent, __none__, rename, merge, isolation, delete — all rolled back)';
end $$;
