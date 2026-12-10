-- Folder management for the Question Bank (rework of topics into first-class folders):
--   1. public.create_topic(p_name, p_actor)       — create an empty folder (idempotent case-insensitive)
--   2. public.rename_topic(p_id, p_name, p_actor) — rename or merge a folder (DEC-041 isolation safe)
--   3. public.delete_topic(p_id, p_actor)         — delete a folder and uncategorize questions safely (never deletes questions)
--   4. public.list_questions(p, p_actor)          — adds '__none__' uncategorized filter + uncategorized_count / all_count
--
-- Security posture (DEC-002 / DEC-041):
--   * All functions are service_role-only (revoked from public, anon, authenticated).
--   * Non-admin teachers never mutate or delete another teacher's folder/questions.

create or replace function public.create_topic(p_name text, p_actor uuid) returns jsonb
language plpgsql set search_path = '' as $$
declare
  v_name text := btrim(regexp_replace(coalesce(p_name, ''), '\s+', ' ', 'g'));
  v_norm text;
  v_id uuid;
  v_actual_name text;
  v_created boolean := false;
  v_count int := 0;
begin
  if p_actor is null or not exists (select 1 from public.profiles where id = p_actor and is_active) then
    raise exception 'You do not have access to this.' using hint = 'validation';
  end if;
  if v_name = '' then
    raise exception 'Folder name is required.' using hint = 'validation';
  end if;
  if char_length(v_name) > 120 then
    raise exception 'Folder name is too long (at most 120 characters).' using hint = 'validation';
  end if;
  if v_name ~ '[<>]' then
    raise exception 'Folder name cannot contain < or >.' using hint = 'validation';
  end if;
  v_norm := public.normalize_text(v_name);
  if v_norm = '__none__' then
    raise exception 'That folder name is reserved.' using hint = 'validation';
  end if;

  select t.id, t.name into v_id, v_actual_name
    from public.topics t
   where public.normalize_text(t.name) = v_norm;

  if v_id is null then
    insert into public.topics (name)
    values (v_name)
    on conflict ((public.normalize_text(name))) do nothing
    returning id, name into v_id, v_actual_name;

    if v_id is not null then
      v_created := true;
      perform public.write_audit(
        p_actor, 'topic.create', 'topic', v_id::text,
        jsonb_build_object('name', v_actual_name)
      );
    else
      select t.id, t.name into v_id, v_actual_name
        from public.topics t
       where public.normalize_text(t.name) = v_norm;
    end if;
  end if;

  select count(*) into v_count
    from public.questions q
   where q.topic_id = v_id
     and not q.is_archived
     and (public._is_staff_admin(p_actor) or q.created_by = p_actor);

  return jsonb_build_object(
    'id', v_id,
    'name', v_actual_name,
    'question_count', v_count,
    'created', v_created
  );
end $$;

create or replace function public.rename_topic(p_id uuid, p_name text, p_actor uuid) returns jsonb
language plpgsql set search_path = '' as $$
declare
  v_name text := btrim(regexp_replace(coalesce(p_name, ''), '\s+', ' ', 'g'));
  v_norm text;
  v_old public.topics%rowtype;
  v_target_id uuid;
  v_target_name text;
  v_is_admin boolean;
  v_has_foreign boolean;
  v_moved int := 0;
  v_merged boolean := false;
  v_scoped boolean := false;
  v_result_id uuid;
  v_result_name text;
begin
  if p_actor is null or not exists (select 1 from public.profiles where id = p_actor and is_active) then
    raise exception 'You do not have access to this.' using hint = 'validation';
  end if;
  if v_name = '' then
    raise exception 'Folder name is required.' using hint = 'validation';
  end if;
  if char_length(v_name) > 120 then
    raise exception 'Folder name is too long (at most 120 characters).' using hint = 'validation';
  end if;
  if v_name ~ '[<>]' then
    raise exception 'Folder name cannot contain < or >.' using hint = 'validation';
  end if;
  v_norm := public.normalize_text(v_name);
  if v_norm = '__none__' then
    raise exception 'That folder name is reserved.' using hint = 'validation';
  end if;

  select * into v_old from public.topics where id = p_id;
  if not found then
    raise exception 'That folder no longer exists.' using hint = 'validation';
  end if;

  v_is_admin := coalesce(public._is_staff_admin(p_actor), false);
  v_has_foreign := exists (
    select 1 from public.questions q
     where q.topic_id = p_id and q.created_by is distinct from p_actor
  );

  select t.id, t.name into v_target_id, v_target_name
    from public.topics t
   where public.normalize_text(t.name) = v_norm;

  if v_is_admin or not v_has_foreign then
    if v_target_id is not null and v_target_id <> p_id then
      update public.questions set topic_id = v_target_id where topic_id = p_id;
      get diagnostics v_moved = row_count;
      delete from public.topics where id = p_id;
      v_merged := true;
      v_result_id := v_target_id;
      v_result_name := v_target_name;
    else
      update public.topics set name = v_name, updated_at = now() where id = p_id;
      select count(*) into v_moved from public.questions where topic_id = p_id;
      v_result_id := p_id;
      v_result_name := v_name;
    end if;
  else
    -- DEC-041: another teacher also uses this folder, so only move the caller's own questions.
    v_scoped := true;
    if v_target_id is null then
      insert into public.topics (name) values (v_name)
      returning id, name into v_target_id, v_target_name;
    end if;
    update public.questions
       set topic_id = v_target_id
     where topic_id = p_id
       and created_by = p_actor;
    get diagnostics v_moved = row_count;
    v_result_id := v_target_id;
    v_result_name := v_target_name;
  end if;

  perform public.write_audit(
    p_actor, 'topic.rename', 'topic', v_result_id::text,
    jsonb_build_object(
      'from', v_old.name,
      'to', v_result_name,
      'moved', v_moved,
      'merged', v_merged,
      'scoped', v_scoped
    )
  );

  return jsonb_build_object(
    'id', v_result_id,
    'name', v_result_name,
    'moved', v_moved,
    'merged', v_merged,
    'scoped', v_scoped
  );
end $$;

create or replace function public.delete_topic(p_id uuid, p_actor uuid) returns jsonb
language plpgsql set search_path = '' as $$
declare
  v_old public.topics%rowtype;
  v_is_admin boolean;
  v_moved int := 0;
  v_deleted boolean := false;
begin
  if p_actor is null or not exists (select 1 from public.profiles where id = p_actor and is_active) then
    raise exception 'You do not have access to this.' using hint = 'validation';
  end if;

  select * into v_old from public.topics where id = p_id;
  if not found then
    raise exception 'That folder no longer exists.' using hint = 'validation';
  end if;

  v_is_admin := coalesce(public._is_staff_admin(p_actor), false);

  if v_is_admin then
    update public.questions set topic_id = null where topic_id = p_id;
    get diagnostics v_moved = row_count;
    delete from public.topics where id = p_id;
    v_deleted := true;
  else
    update public.questions
       set topic_id = null
     where topic_id = p_id
       and created_by = p_actor;
    get diagnostics v_moved = row_count;

    if not exists (select 1 from public.questions where topic_id = p_id) then
      delete from public.topics where id = p_id;
      v_deleted := true;
    end if;
  end if;

  perform public.write_audit(
    p_actor, 'topic.delete', 'topic', p_id::text,
    jsonb_build_object(
      'name', v_old.name,
      'uncategorized', v_moved,
      'deleted', v_deleted
    )
  );

  return jsonb_build_object(
    'id', p_id,
    'name', v_old.name,
    'uncategorized', v_moved,
    'deleted', v_deleted
  );
end $$;

-- Update list_questions to support topic = '__none__' (Uncategorized) and return folder counts.
create or replace function public.list_questions(p jsonb, p_actor uuid) returns jsonb
language plpgsql stable set search_path = '' as $$
declare
  v_q text := nullif(btrim(coalesce(p ->> 'q', '')), '');
  v_like text;
  v_topic text := nullif(public.normalize_text(p ->> 'topic'), '');
  v_diff text := nullif(p ->> 'difficulty', '');
  v_type text := nullif(p ->> 'type', '');
  v_label text := nullif(public.normalize_text(p ->> 'class_label'), '');
  v_archived boolean := coalesce((p ->> 'archived')::boolean, false);
  v_used text := coalesce(nullif(p ->> 'used', ''), 'any');
  v_page int := greatest(coalesce((p ->> 'page')::int, 1), 1);
  v_size int := least(greatest(coalesce((p ->> 'page_size')::int, 25), 1), 100);
  v_sort text := coalesce(nullif(p ->> 'sort', ''), 'newest');
  v_total int;
  v_uncategorized int;
  v_all_active int;
  v_items jsonb;
begin
  if v_q is not null then
    v_like := '%' || replace(replace(replace(v_q, '\', '\\'), '%', '\%'), '_', '\_') || '%';
  end if;

  with filtered as (
    select q.*, t.name as topic_name,
           (select count(distinct eq.exam_id) from public.exam_questions eq where eq.question_id = q.id) as used_in_exams
    from public.questions q
    left join public.topics t on t.id = q.topic_id
    where q.is_archived = v_archived
      and (public._is_staff_admin(p_actor) or q.created_by = p_actor)
      and (v_like is null or q.body ilike v_like escape '\')
      and (v_topic is null
           or (v_topic = '__none__' and q.topic_id is null)
           or public.normalize_text(t.name) = v_topic)
      and (v_diff is null or q.difficulty::text = v_diff)
      and (v_type is null or q.type::text = v_type)
      and (v_label is null or exists (select 1 from public.question_class_labels l where l.question_id = q.id and l.label_normalized = v_label))
  ), usage_filtered as (
    select * from filtered
    where v_used = 'any' or (v_used = 'unused' and used_in_exams = 0) or (v_used = 'used' and used_in_exams > 0)
  ), page as (
    select f.*, row_number() over (
      order by case when v_sort = 'oldest' then f.created_at end asc,
               case when v_sort = 'difficulty' then array_position(array['easy', 'medium', 'hots'], f.difficulty::text) end asc,
               case when v_sort = 'body' then f.body end asc,
               f.created_at desc) as rn
    from usage_filtered f
    order by rn
    limit v_size offset (v_page - 1) * v_size
  )
  select (select count(*) from usage_filtered),
         coalesce((select jsonb_agg(jsonb_build_object(
             'id', pg.id, 'type', pg.type, 'body', pg.body, 'topic', pg.topic_name, 'difficulty', pg.difficulty,
             'weight', pg.default_weight,
             'class_labels', coalesce((select jsonb_agg(l.label_display order by l.label_normalized) from public.question_class_labels l where l.question_id = pg.id), '[]'::jsonb),
             'has_audio', exists (select 1 from public.question_media qm join public.media_files m on m.id = qm.media_id
                                  where m.kind = 'audio' and (qm.question_id = pg.id or (qm.passage_id is not null and qm.passage_id = pg.passage_id))),
             'has_image', exists (select 1 from public.question_media qm join public.media_files m on m.id = qm.media_id
                                  where m.kind = 'image' and (qm.question_id = pg.id or (qm.passage_id is not null and qm.passage_id = pg.passage_id))),
             'has_passage', pg.passage_id is not null,
             'used_in_exams', pg.used_in_exams, 'is_archived', pg.is_archived, 'updated_at', pg.updated_at) order by pg.rn) from page pg), '[]'::jsonb)
  into v_total, v_items;

  select count(*) filter (where q.topic_id is null),
         count(*)
    into v_uncategorized, v_all_active
    from public.questions q
   where not q.is_archived
     and (public._is_staff_admin(p_actor) or q.created_by = p_actor);

  return jsonb_build_object(
    'items', v_items,
    'total', v_total,
    'page', v_page,
    'page_size', v_size,
    'uncategorized_count', coalesce(v_uncategorized, 0),
    'all_count', coalesce(v_all_active, 0)
  );
end $$;

revoke execute on function public.create_topic(text, uuid) from public, anon, authenticated;
revoke execute on function public.rename_topic(uuid, text, uuid) from public, anon, authenticated;
revoke execute on function public.delete_topic(uuid, uuid) from public, anon, authenticated;
revoke execute on function public.list_questions(jsonb, uuid) from public, anon, authenticated;

grant execute on function public.create_topic(text, uuid) to service_role;
grant execute on function public.rename_topic(uuid, text, uuid) to service_role;
grant execute on function public.delete_topic(uuid, uuid) to service_role;
grant execute on function public.list_questions(jsonb, uuid) to service_role;
