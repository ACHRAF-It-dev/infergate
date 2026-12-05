CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE users (
  id            BIGSERIAL PRIMARY KEY,
  username      VARCHAR(32) NOT NULL UNIQUE,
  password_hash TEXT        NOT NULL,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE auth_tokens (
  token_hash CHAR(64)    PRIMARY KEY,
  user_id    BIGINT      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX idx_tokens_user ON auth_tokens(user_id);

CREATE TABLE models (
  key             VARCHAR(16) PRIMARY KEY,
  display_name    VARCHAR(64) NOT NULL,
  gguf_file       VARCHAR(128) NOT NULL,
  params_millions INT NOT NULL,
  upstream_path   VARCHAR(32) NOT NULL,
  is_active       BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE chat_sessions (
  id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id    BIGINT      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  model_key  VARCHAR(16) NOT NULL REFERENCES models(key),
  title      VARCHAR(80) NOT NULL DEFAULT 'New chat',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_sessions_user_updated ON chat_sessions(user_id, updated_at DESC);

CREATE TABLE messages (
  id          BIGSERIAL PRIMARY KEY,
  session_id  UUID        NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
  role        VARCHAR(10) NOT NULL CHECK (role IN ('user','assistant')),
  content     TEXT        NOT NULL,
  model_key   VARCHAR(16) REFERENCES models(key),
  token_count INT,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_messages_session ON messages(session_id, id);

CREATE TABLE inference_logs (
  id                 BIGSERIAL PRIMARY KEY,
  user_id            BIGINT      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  session_id         UUID        REFERENCES chat_sessions(id) ON DELETE SET NULL,
  message_id         BIGINT      REFERENCES messages(id) ON DELETE SET NULL,
  model_key          VARCHAR(16) NOT NULL REFERENCES models(key),
  worker_addr        VARCHAR(64),
  status             VARCHAR(10) NOT NULL CHECK (status IN ('ok','error','timeout')),
  http_status        SMALLINT,
  prompt_tokens      INT,
  completion_tokens  INT,
  gateway_latency_ms INT NOT NULL,
  inference_ms       INT,
  tokens_per_sec     NUMERIC(8,2),
  error              TEXT,
  created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_logs_model_time ON inference_logs(model_key, created_at DESC);
CREATE INDEX idx_logs_user_time  ON inference_logs(user_id, created_at DESC);

INSERT INTO models (key, display_name, gguf_file, params_millions, upstream_path, is_active) VALUES
  ('smol135', 'SmolLM2 135M Instruct', 'SmolLM2-135M-Instruct-Q4_K_M.gguf', 135, '/smol135/', TRUE),
  ('smol360', 'SmolLM2 360M Instruct', 'SmolLM2-360M-Instruct-Q4_K_M.gguf', 360, '/smol360/', TRUE),
  ('qwen05',  'Qwen2.5 0.5B Instruct', 'qwen2.5-0.5b-instruct-q4_k_m.gguf', 494, '/qwen05/',  TRUE);
