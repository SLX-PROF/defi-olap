-- ============================================================
-- Служебная БД для Apache Airflow
-- (официальный образ postgres не поддерживает POSTGRES_MULTIPLE_DATABASES,
--  поэтому создаём базу и пользователя явно)
-- ============================================================

-- Таблица пользователей API
CREATE TABLE IF NOT EXISTS api_users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    hashed_password VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'analyst', -- roles: analyst, investor, admin
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Журнал запросов к API
CREATE TABLE IF NOT EXISTS query_log (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES api_users(id),
    endpoint VARCHAR(100) NOT NULL,
    params TEXT,
    duration_ms INT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Administrator is provisioned at deployment with a generated password.
-- ============================================================
-- Метаданные проекта DeFi OLAP (пользователи, роли, журнал запросов)
-- Будет дополнено на Шаге 6
-- ============================================================
-- ... остальное содержимое файла ...