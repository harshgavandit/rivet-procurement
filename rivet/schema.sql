CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS organizations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), name text NOT NULL, slug text UNIQUE NOT NULL,
  settings jsonb NOT NULL DEFAULT '{"weights":{"cost":45,"delivery":25,"availability":15,"payment":5,"performance":10},"minimum_quotes":2,"minimum_payment_days":15,"maximum_tax_pct":25}',
  created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS policy_revision bigint NOT NULL DEFAULT 0;
CREATE TABLE IF NOT EXISTS users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id uuid REFERENCES organizations, email text NOT NULL,
  name text NOT NULL, password_hash text NOT NULL, active boolean NOT NULL DEFAULT true,
  role text NOT NULL CHECK(role IN ('super_admin','org_admin','manager','employee','approver')),
  CHECK((org_id IS NULL) = (role = 'super_admin'))
);
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_email_key;
CREATE UNIQUE INDEX IF NOT EXISTS users_organization_email ON users(org_id,lower(email)) WHERE org_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS users_platform_email ON users(lower(email)) WHERE org_id IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS users_tenant_identity ON users(org_id,id);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash text PRIMARY KEY, user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE, expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS rate_windows (
  key text NOT NULL, bucket bigint NOT NULL, hits integer NOT NULL, PRIMARY KEY(key,bucket)
);
CREATE TABLE IF NOT EXISTS tenant_counters (
  org_id uuid NOT NULL REFERENCES organizations, stream text NOT NULL,
  last_number bigint NOT NULL CHECK(last_number > 0), PRIMARY KEY(org_id,stream)
);
CREATE TABLE IF NOT EXISTS suppliers (
  id uuid DEFAULT gen_random_uuid(), org_id uuid NOT NULL REFERENCES organizations, name text NOT NULL,
  category text NOT NULL, email text NOT NULL, contact text NOT NULL, products jsonb NOT NULL,
  on_time_pct numeric(5,2) NOT NULL, rating numeric(3,2) NOT NULL, payment_days integer NOT NULL,
  active boolean NOT NULL DEFAULT true, created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(org_id,id), UNIQUE(org_id,name)
);
CREATE TABLE IF NOT EXISTS requests (
  id uuid DEFAULT gen_random_uuid(), org_id uuid NOT NULL REFERENCES organizations, number bigint NOT NULL,
  owner_id uuid NOT NULL REFERENCES users, title text NOT NULL, department text NOT NULL,
  priority text NOT NULL CHECK(priority IN ('low','normal','high','urgent')),
  budget numeric(14,2) NOT NULL CHECK(budget > 0), delivery_date date NOT NULL, items jsonb NOT NULL,
  status text NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','submitted','in_review','pending_approval','approved','rejected','ordered')),
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  submitted_at timestamptz, PRIMARY KEY(org_id,id), UNIQUE(org_id,number)
);
CREATE TABLE IF NOT EXISTS documents (
  id uuid DEFAULT gen_random_uuid(), org_id uuid NOT NULL REFERENCES organizations, request_id uuid,
  kind text NOT NULL CHECK(kind IN ('quotation','supporting','contract','policy','guideline','historical_contract')),
  title text NOT NULL, filename text NOT NULL, pages jsonb NOT NULL, uploaded_by uuid NOT NULL REFERENCES users,
  extracted jsonb, extraction_status text NOT NULL DEFAULT 'pending', created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(org_id,id), FOREIGN KEY(org_id,request_id) REFERENCES requests
);
CREATE TABLE IF NOT EXISTS policy_chunks (
  org_id uuid NOT NULL, document_id uuid NOT NULL, page integer NOT NULL, part integer NOT NULL,
  body text NOT NULL, fts tsvector GENERATED ALWAYS AS (to_tsvector('english',body)) STORED,
  embedding vector(256) NOT NULL, embedding_space text NOT NULL,
  PRIMARY KEY(org_id,document_id,page,part), FOREIGN KEY(org_id,document_id) REFERENCES documents ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS policy_chunks_fts ON policy_chunks USING gin(fts);
CREATE TABLE IF NOT EXISTS quotes (
  id uuid DEFAULT gen_random_uuid(), org_id uuid NOT NULL, request_id uuid NOT NULL, supplier_id uuid NOT NULL,
  document_id uuid NOT NULL, status text NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','validated','needs_correction','corrected')),
  data jsonb, alerts jsonb NOT NULL DEFAULT '[]', revision integer NOT NULL DEFAULT 1, created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(org_id,id), UNIQUE(org_id,request_id,supplier_id),
  FOREIGN KEY(org_id,request_id) REFERENCES requests, FOREIGN KEY(org_id,supplier_id) REFERENCES suppliers,
  FOREIGN KEY(org_id,document_id) REFERENCES documents
);
ALTER TABLE quotes ADD COLUMN IF NOT EXISTS evidence_version integer NOT NULL DEFAULT 0;
CREATE TABLE IF NOT EXISTS workflows (
  id uuid DEFAULT gen_random_uuid(), org_id uuid NOT NULL, request_id uuid NOT NULL, created_by uuid NOT NULL REFERENCES users,
  status text NOT NULL CHECK(status IN ('queued','waiting_review','failed','completed','rejected','superseded')),
  settings jsonb NOT NULL, stage integer NOT NULL DEFAULT 0, available_at timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
  PRIMARY KEY(org_id,id), FOREIGN KEY(org_id,request_id) REFERENCES requests
);
CREATE UNIQUE INDEX IF NOT EXISTS workflow_one_active ON workflows(org_id,request_id)
  WHERE status IN ('queued','waiting_review','failed');
CREATE INDEX IF NOT EXISTS workflow_queue ON workflows(org_id,available_at) WHERE status='queued';
CREATE TABLE IF NOT EXISTS stages (
  org_id uuid NOT NULL, workflow_id uuid NOT NULL, position integer NOT NULL, name text NOT NULL, status text NOT NULL DEFAULT 'pending',
  attempts integer NOT NULL DEFAULT 0, retry_count integer NOT NULL DEFAULT 0, result jsonb, error text,
  started_at timestamptz, finished_at timestamptz, PRIMARY KEY(org_id,workflow_id,position),
  FOREIGN KEY(org_id,workflow_id) REFERENCES workflows
);
CREATE TABLE IF NOT EXISTS stage_attempts (
  org_id uuid NOT NULL, workflow_id uuid NOT NULL, position integer NOT NULL, attempt integer NOT NULL,
  status text NOT NULL, error text, started_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
  PRIMARY KEY(org_id,workflow_id,position,attempt),
  FOREIGN KEY(org_id,workflow_id,position) REFERENCES stages
);
CREATE TABLE IF NOT EXISTS decisions (
  id uuid DEFAULT gen_random_uuid(), org_id uuid NOT NULL, request_id uuid NOT NULL, workflow_id uuid,
  author_id uuid NOT NULL REFERENCES users, author_name text NOT NULL, action text NOT NULL, comment text NOT NULL,
  quote_id uuid, snapshot jsonb, created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(org_id,id), FOREIGN KEY(org_id,request_id) REFERENCES requests,
  FOREIGN KEY(org_id,workflow_id) REFERENCES workflows, FOREIGN KEY(org_id,quote_id) REFERENCES quotes
);
CREATE TABLE IF NOT EXISTS orders (
  id uuid DEFAULT gen_random_uuid(), org_id uuid NOT NULL, request_id uuid NOT NULL, quote_id uuid NOT NULL,
  number bigint NOT NULL, status text NOT NULL CHECK(status IN ('issued','acknowledged','received','cancelled')),
  total numeric(14,2) NOT NULL, savings numeric(14,2) NOT NULL, snapshot jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(org_id,id),
  FOREIGN KEY(org_id,request_id) REFERENCES requests, FOREIGN KEY(org_id,quote_id) REFERENCES quotes
);
ALTER TABLE orders DROP CONSTRAINT IF EXISTS orders_org_id_request_id_key;
CREATE UNIQUE INDEX IF NOT EXISTS orders_one_non_cancelled ON orders(org_id,request_id) WHERE status<>'cancelled';
CREATE UNIQUE INDEX IF NOT EXISTS orders_tenant_number ON orders(org_id,number);
CREATE INDEX IF NOT EXISTS orders_request_history ON orders(org_id,request_id,number DESC);
UPDATE requests r SET status='draft',submitted_at=NULL,updated_at=now()
  WHERE r.status='ordered'
    AND EXISTS(SELECT 1 FROM orders o WHERE (o.org_id,o.request_id)=(r.org_id,r.id) AND o.status='cancelled')
    AND NOT EXISTS(SELECT 1 FROM orders o WHERE (o.org_id,o.request_id)=(r.org_id,r.id) AND o.status<>'cancelled');
CREATE TABLE IF NOT EXISTS tool_proposals (
  id uuid DEFAULT gen_random_uuid(), org_id uuid NOT NULL, request_id uuid NOT NULL, approval_id uuid NOT NULL,
  actor_id uuid NOT NULL REFERENCES users, order_id uuid, created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL DEFAULT (now()+interval '30 minutes'),
  PRIMARY KEY(org_id,id), UNIQUE(org_id,approval_id),
  FOREIGN KEY(org_id,request_id) REFERENCES requests, FOREIGN KEY(org_id,approval_id) REFERENCES decisions,
  FOREIGN KEY(org_id,order_id) REFERENCES orders
);
CREATE TABLE IF NOT EXISTS ai_traces (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, org_id uuid NOT NULL REFERENCES organizations, workflow_id uuid,
  operation text NOT NULL, provider text NOT NULL, model text NOT NULL, latency_ms integer NOT NULL,
  input_tokens integer NOT NULL, output_tokens integer NOT NULL, estimated_usd numeric(15,8),
  error_code text, created_at timestamptz NOT NULL DEFAULT now(), FOREIGN KEY(org_id,workflow_id) REFERENCES workflows
);
CREATE INDEX IF NOT EXISTS ai_traces_recent ON ai_traces(org_id,id DESC);
ALTER TABLE ai_traces ADD COLUMN IF NOT EXISTS public_id uuid NOT NULL DEFAULT gen_random_uuid();

ALTER TABLE requests ALTER COLUMN number DROP IDENTITY IF EXISTS;
ALTER TABLE orders ALTER COLUMN number DROP IDENTITY IF EXISTS;
INSERT INTO tenant_counters(org_id,stream,last_number)
  SELECT org_id,'request',max(number) FROM requests GROUP BY org_id
  ON CONFLICT(org_id,stream) DO UPDATE SET last_number=greatest(tenant_counters.last_number,excluded.last_number);
INSERT INTO tenant_counters(org_id,stream,last_number)
  SELECT org_id,'order',max(number) FROM orders GROUP BY org_id
  ON CONFLICT(org_id,stream) DO UPDATE SET last_number=greatest(tenant_counters.last_number,excluded.last_number);

CREATE OR REPLACE FUNCTION assign_rivet_number() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.number IS NULL THEN
    INSERT INTO tenant_counters(org_id,stream,last_number) VALUES(NEW.org_id,TG_ARGV[0],1)
    ON CONFLICT(org_id,stream) DO UPDATE SET last_number=tenant_counters.last_number+1
    RETURNING last_number INTO NEW.number;
  END IF;
  RETURN NEW;
END $$;

CREATE OR REPLACE TRIGGER assign_request_number BEFORE INSERT ON requests
  FOR EACH ROW EXECUTE FUNCTION assign_rivet_number('request');
CREATE OR REPLACE TRIGGER assign_order_number BEFORE INSERT ON orders
  FOR EACH ROW EXECUTE FUNCTION assign_rivet_number('order');

DO $$
DECLARE table_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['tenant_counters','suppliers','requests','documents','policy_chunks','quotes','workflows','stages','stage_attempts','decisions','orders','tool_proposals','ai_traces'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',table_name);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',table_name);
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname='public' AND tablename=table_name AND policyname='tenant_scope') THEN
      EXECUTE format('CREATE POLICY tenant_scope ON %I USING (org_id = nullif(current_setting(''rivet.org_id'',true),'''')::uuid) WITH CHECK (org_id = nullif(current_setting(''rivet.org_id'',true),'''')::uuid)',table_name);
    END IF;
  END LOOP;
END $$;

DO $$
DECLARE referenced record;
BEGIN
  FOR referenced IN SELECT * FROM (VALUES ('requests','owner_id'),('documents','uploaded_by'),
    ('workflows','created_by'),('decisions','author_id'),('tool_proposals','actor_id')) AS relation(table_name, user_column)
  LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname=referenced.table_name||'_tenant_user'
                   AND connamespace='public'::regnamespace) THEN
      EXECUTE format('ALTER TABLE %I ADD CONSTRAINT %I FOREIGN KEY (org_id,%I) REFERENCES users(org_id,id)',
                  referenced.table_name,referenced.table_name||'_tenant_user',referenced.user_column);
    END IF;
  END LOOP;
END $$;
