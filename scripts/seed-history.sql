UPDATE output_file_analyses
SET parsed_metrics = jsonb_set(parsed_metrics, '{date}', to_jsonb(to_char(now(), 'YYYY-MM-DD')), true),
    completed_at = now()
WHERE id IN (
  '44444444-4444-4444-8444-444444444401',
  '44444444-4444-4444-8444-444444444402',
  '44444444-4444-4444-8444-444444444403',
  '44444444-4444-4444-8444-444444444404',
  '44444444-4444-4444-8444-444444444405'
);

-- Category grades and plain-language findings on the seeded systems,
-- plus one score a day for 28 days so the trend is a full month.

UPDATE output_file_analyses SET parsed_metrics = '{
  "hostname":"aix-db-02",
  "categories":{"paging_swap":{"status":"critical"},"cpu_processor":{"status":"pass"},"filesystem":{"status":"warning"},"errpt_error_report":{"status":"critical"}},
  "assessment":{"checks":[
    {"title":"Paging space","issues":[
      {"grade":"Critical","attribute":"paging percent used","value":"96","threshold":"90","interpretation":"The LPAR stalls when the OS needs a free page and paging space is already full.","action":"Add paging space: chps -s 4 paging00."},
      {"grade":"Pass","attribute":"oslevel","value":"7200-05-03-2148","action":"None."}
    ]}
  ]}
}'::jsonb WHERE id = '44444444-4444-4444-8444-444444444401';

UPDATE output_file_analyses SET parsed_metrics = '{
  "hostname":"aix-mq-03",
  "categories":{"cpu_processor":{"status":"warning"},"errpt_error_report":{"status":"warning"},"filesystem":{"status":"pass"}},
  "assessment":{"checks":[
    {"title":"Error log","issues":[
      {"grade":"Moderate","attribute":"errpt hardware","value":"14 entries in 24h","threshold":"5 entries","interpretation":"Repeated hardware errors usually mean an adapter is dropping packets, and the queue manager will stall with them.","action":"Run errpt -d H and replace the adapter if the same CRC repeats."}
    ]}
  ]}
}'::jsonb WHERE id = '44444444-4444-4444-8444-444444444402';

UPDATE output_file_analyses SET parsed_metrics = '{
  "hostname":"lpar-pay-01",
  "categories":{"filesystem":{"status":"warning"},"cpu_processor":{"status":"pass"},"memory":{"status":"low"}},
  "assessment":{"checks":[
    {"title":"Filesystem","issues":[
      {"grade":"Low","attribute":"/var percent used","value":"81","threshold":"80","interpretation":"When /var fills, errpt and install logs stop, and the next change has no record.","action":"Grow /var: chfs -a size=+1G /var."}
    ]}
  ]}
}'::jsonb WHERE id = '44444444-4444-4444-8444-444444444403';

UPDATE output_file_analyses SET parsed_metrics = '{
  "hostname":"lpar-web-04",
  "categories":{"cpu_processor":{"status":"pass"},"filesystem":{"status":"pass"},"memory":{"status":"pass"},"network_interfaces":{"status":"pass"}},
  "assessment":{"checks":[
    {"title":"Technology level","issues":[
      {"grade":"Pass","attribute":"oslevel","value":"7200-05-07-2538","action":"None."}
    ]}
  ]}
}'::jsonb WHERE id = '44444444-4444-4444-8444-444444444404';

UPDATE output_file_analyses SET parsed_metrics = '{
  "hostname":"vios-01",
  "categories":{"sea_virtual_ethernet":{"status":"critical"},"cpu_processor":{"status":"warning"},"filesystem":{"status":"pass"}},
  "assessment":{"checks":[
    {"title":"VIOS fix level","issues":[
      {"grade":"Critical","attribute":"ioslevel","value":"3.1.4.10","threshold":"a supported fix pack","interpretation":"A VIOS behind its fix window can drop the shared Ethernet adapter for every LPAR on the frame.","action":"Update the VIOS to a supported fix pack."}
    ]}
  ]}
}'::jsonb WHERE id = '44444444-4444-4444-8444-444444444405';

INSERT INTO upload_records (id, filename, original_name, file_size, checksum, content_type, status, created_at, updated_at)
SELECT
  ('66666666-6666-4666-8666-' || lpad((series_base + n)::text, 12, '0'))::uuid,
  hostname || '-day-' || n || '.txt',
  hostname || '-day-' || n || '.txt',
  1200,
  md5(hostname || '-' || n::text),
  'text/plain',
  'completed',
  now() - (n || ' days')::interval,
  now()
FROM (
  SELECT hosts.hostname, hosts.series_base, n.n
  FROM (VALUES
    ('aix-db-02', 1000),
    ('aix-mq-03', 1100),
    ('lpar-pay-01', 1200),
    ('lpar-web-04', 1300),
    ('vios-01', 1400),
    ('aix-lab-01', 1500),
    ('e2e-host', 1600)
  ) AS hosts(hostname, series_base)
  CROSS JOIN generate_series(1, 28) AS n(n)
) days
ON CONFLICT (id) DO NOTHING;

INSERT INTO output_file_analyses (
  id, upload_id, asset_id, tenant_id, os_type, parser_used, parsed_metrics,
  overall_health_score, overall_status, health_checks, raw_sections, status, error_message, created_at, completed_at
)
SELECT
  ('77777777-7777-4777-8777-' || lpad((series_base + n)::text, 12, '0'))::uuid,
  ('66666666-6666-4666-8666-' || lpad((series_base + n)::text, 12, '0'))::uuid,
  asset_id,
  client_id,
  'AIX',
  'rulebook',
  jsonb_build_object('hostname', hostname, 'date', to_char(now() - (n || ' days')::interval, 'YYYY-MM-DD')),
  LEAST(96, GREATEST(30, base_score + ((n % 5) - 2) * 4)),
  CASE WHEN base_score < 50 THEN 'critical' WHEN base_score < 85 THEN 'warning' ELSE 'healthy' END,
  '[]'::jsonb,
  '{}'::jsonb,
  'completed',
  '',
  now() - (n || ' days')::interval,
  now() - (n || ' days')::interval
FROM (
  SELECT hosts.asset_id, hosts.client_id, hosts.hostname, hosts.base_score, hosts.series_base, n.n
  FROM (VALUES
    ('22222222-2222-4222-8222-222222222201'::uuid, '21cec68e-f289-4272-9388-90654321d7f1'::uuid, 'aix-db-02', 42, 1000),
    ('22222222-2222-4222-8222-222222222202'::uuid, '21cec68e-f289-4272-9388-90654321d7f1'::uuid, 'aix-mq-03', 61, 1100),
    ('22222222-2222-4222-8222-222222222203'::uuid, '11111111-1111-4111-8111-111111111111'::uuid, 'lpar-pay-01', 78, 1200),
    ('22222222-2222-4222-8222-222222222204'::uuid, '11111111-1111-4111-8111-111111111111'::uuid, 'lpar-web-04', 88, 1300),
    ('22222222-2222-4222-8222-222222222205'::uuid, '11111111-1111-4111-8111-111111111111'::uuid, 'vios-01', 55, 1400),
    ('9f880f23-7e43-4e44-98b2-e1f6815e11f9'::uuid, '21cec68e-f289-4272-9388-90654321d7f1'::uuid, 'aix-lab-01', 100, 1500),
    ('d42537cc-b2b3-44c0-b111-57414ce734e3'::uuid, '68464ce3-bbdf-4dab-95eb-57f1ab090f00'::uuid, 'e2e-cdd7b83d', 36, 1600)
  ) AS hosts(asset_id, client_id, hostname, base_score, series_base)
  CROSS JOIN generate_series(1, 28) AS n(n)
) days
ON CONFLICT (id) DO NOTHING;
