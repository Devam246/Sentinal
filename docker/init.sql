\getenv runtime_password SENTINEL_DB_PASSWORD
CREATE ROLE sentinel_runtime LOGIN PASSWORD :'runtime_password';
REVOKE ALL ON DATABASE sentinel FROM PUBLIC;
GRANT CONNECT ON DATABASE sentinel TO sentinel_runtime;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
