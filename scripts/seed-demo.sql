INSERT INTO clients (id, name, is_active, created_at, updated_at)
VALUES ('11111111-1111-4111-8111-111111111111', 'Cedar Power', true, now(), now())
ON CONFLICT (id) DO NOTHING;

INSERT INTO assets (id, tenant_id, hostname, machine_id, os_version, system_type, health_score, status, created_at, updated_at)
VALUES
  ('22222222-2222-4222-8222-222222222201', '21cec68e-f289-4272-9388-90654321d7f1', 'aix-db-02', 'db02', '7200-05-03-2148', 'OTHER', 42, 'CRITICAL', now(), now()),
  ('22222222-2222-4222-8222-222222222202', '21cec68e-f289-4272-9388-90654321d7f1', 'aix-mq-03', 'mq03', '7200-04-02-2028', 'OTHER', 61, 'WARNING', now(), now()),
  ('22222222-2222-4222-8222-222222222203', '11111111-1111-4111-8111-111111111111', 'lpar-pay-01', 'pay01', '7200-05-07-2538', 'OTHER', 78, 'WARNING', now(), now()),
  ('22222222-2222-4222-8222-222222222204', '11111111-1111-4111-8111-111111111111', 'lpar-web-04', 'web04', '7200-05-07-2538', 'OTHER', 88, 'ONLINE', now(), now()),
  ('22222222-2222-4222-8222-222222222205', '11111111-1111-4111-8111-111111111111', 'vios-01', 'vios01', '3.1.4.10', 'OTHER', 55, 'CRITICAL', now(), now())
ON CONFLICT (id) DO NOTHING;

INSERT INTO upload_records (id, filename, original_name, file_size, checksum, content_type, status, created_at, updated_at)
VALUES
  ('33333333-3333-4333-8333-333333333301', 'aix-db-02.txt', 'aix-db-02.txt', 800, 'db02checksum', 'text/plain', 'completed', now() - interval '2 days', now()),
  ('33333333-3333-4333-8333-333333333302', 'aix-mq-03.txt', 'aix-mq-03.txt', 800, 'mq03checksum', 'text/plain', 'completed', now() - interval '2 days', now()),
  ('33333333-3333-4333-8333-333333333303', 'lpar-pay-01.txt', 'lpar-pay-01.txt', 800, 'pay01checksum', 'text/plain', 'completed', now() - interval '2 days', now()),
  ('33333333-3333-4333-8333-333333333304', 'lpar-web-04.txt', 'lpar-web-04.txt', 800, 'web04checksum', 'text/plain', 'completed', now() - interval '2 days', now()),
  ('33333333-3333-4333-8333-333333333305', 'vios-01.txt', 'vios-01.txt', 800, 'vios01checksum', 'text/plain', 'completed', now() - interval '2 days', now())
ON CONFLICT (id) DO NOTHING;

INSERT INTO output_file_analyses (
  id, upload_id, asset_id, tenant_id, os_type, parser_used, parsed_metrics,
  overall_health_score, overall_status, health_checks, raw_sections, status, error_message, created_at, completed_at
) VALUES
  ('44444444-4444-4444-8444-444444444401', '33333333-3333-4333-8333-333333333301', '22222222-2222-4222-8222-222222222201', '21cec68e-f289-4272-9388-90654321d7f1', 'AIX', 'rulebook',
   '{"hostname":"aix-db-02","assessment":{"checks":[{"title":"Paging space","issues":[{"grade":"Critical","attribute":"paging percent used","value":"96","action":"Add paging space: chps -s 4 paging00."},{"grade":"Pass","attribute":"oslevel","value":"7200-05-03-2148","action":"None."}]}]}}'::jsonb,
   42, 'critical', '[]'::jsonb, '{}'::jsonb, 'completed', '', now(), now()),
  ('44444444-4444-4444-8444-444444444402', '33333333-3333-4333-8333-333333333302', '22222222-2222-4222-8222-222222222202', '21cec68e-f289-4272-9388-90654321d7f1', 'AIX', 'rulebook',
   '{"hostname":"aix-mq-03","assessment":{"checks":[{"title":"Error log","issues":[{"grade":"Moderate","attribute":"errpt hardware","value":"14 entries in 24h","action":"Run errpt -d H and replace the adapter if the same CRC repeats."}]}]}}'::jsonb,
   61, 'warning', '[]'::jsonb, '{}'::jsonb, 'completed', '', now(), now()),
  ('44444444-4444-4444-8444-444444444403', '33333333-3333-4333-8333-333333333303', '22222222-2222-4222-8222-222222222203', '11111111-1111-4111-8111-111111111111', 'AIX', 'rulebook',
   '{"hostname":"lpar-pay-01","assessment":{"checks":[{"title":"Filesystem","issues":[{"grade":"Low","attribute":"/var percent used","value":"81","action":"Grow /var: chfs -a size=+1G /var."}]}]}}'::jsonb,
   78, 'warning', '[]'::jsonb, '{}'::jsonb, 'completed', '', now(), now()),
  ('44444444-4444-4444-8444-444444444404', '33333333-3333-4333-8333-333333333304', '22222222-2222-4222-8222-222222222204', '11111111-1111-4111-8111-111111111111', 'AIX', 'rulebook',
   '{"hostname":"lpar-web-04","assessment":{"checks":[{"title":"Technology level","issues":[{"grade":"Pass","attribute":"oslevel","value":"7200-05-07-2538","action":"None."}]}]}}'::jsonb,
   88, 'healthy', '[]'::jsonb, '{}'::jsonb, 'completed', '', now(), now()),
  ('44444444-4444-4444-8444-444444444405', '33333333-3333-4333-8333-333333333305', '22222222-2222-4222-8222-222222222205', '11111111-1111-4111-8111-111111111111', 'AIX', 'rulebook',
   '{"hostname":"vios-01","assessment":{"checks":[{"title":"VIOS fix level","issues":[{"grade":"Critical","attribute":"ioslevel","value":"3.1.4.10","action":"Update the VIOS to a supported fix pack."}]}]}}'::jsonb,
   55, 'critical', '[]'::jsonb, '{}'::jsonb, 'completed', '', now(), now())
ON CONFLICT (id) DO NOTHING;

INSERT INTO alerts (id, asset_id, client_id, severity, title, description, status, escalation_count, metric_key, metric_value, threshold_critical, created_at, updated_at)
VALUES
  ('55555555-5555-4555-8555-555555555501', '22222222-2222-4222-8222-222222222201', '21cec68e-f289-4272-9388-90654321d7f1', 'critical', 'Paging space at 96 percent', 'paging00 is above 90.', 'OPEN', 1, 'paging_percent', 96, 90, now() - interval '1 day', now()),
  ('55555555-5555-4555-8555-555555555502', '22222222-2222-4222-8222-222222222202', '21cec68e-f289-4272-9388-90654321d7f1', 'warning', '14 hardware errpt entries', 'errpt -d H shows 14 entries.', 'ACKNOWLEDGED', 0, 'errpt_hardware', 14, 5, now() - interval '3 days', now()),
  ('55555555-5555-4555-8555-555555555503', '22222222-2222-4222-8222-222222222205', '11111111-1111-4111-8111-111111111111', 'critical', 'VIOS below supported fix level', 'ioslevel 3.1.4.10 is past the fix window.', 'ESCALATED', 2, 'ioslevel', 0, 0, now() - interval '5 days', now()),
  ('55555555-5555-4555-8555-555555555504', '22222222-2222-4222-8222-222222222203', '11111111-1111-4111-8111-111111111111', 'informational', '/var at 81 percent', '/var is above 80.', 'RESOLVED', 0, 'var_percent', 81, 90, now() - interval '12 days', now())
ON CONFLICT (id) DO NOTHING;
