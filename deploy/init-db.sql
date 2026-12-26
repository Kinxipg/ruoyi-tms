-- Langfuse 主库与 Agent checkpointer 库初始化（PostgreSQL 16）
CREATE USER agent WITH PASSWORD 'agent123';
CREATE DATABASE agent_state OWNER agent;
\connect agent_state
GRANT ALL PRIVILEGES ON SCHEMA public TO agent;
