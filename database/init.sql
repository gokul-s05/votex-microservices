CREATE TABLE IF NOT EXISTS votes (
    id UUID PRIMARY KEY,
    vote VARCHAR(10) NOT NULL
        CHECK (vote IN ('python', 'java')),
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);