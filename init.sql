-- Loan Eligibility System — DB initialisation

CREATE TABLE IF NOT EXISTS loan_applications (
    id                  SERIAL PRIMARY KEY,
    loan_id             VARCHAR(36)    UNIQUE NOT NULL,
    username            VARCHAR(255)   NOT NULL,
    cibil_score         INTEGER        NOT NULL,
    annual_income       DOUBLE PRECISION NOT NULL,
    loan_amount         DOUBLE PRECISION NOT NULL,
    loan_tenure_months  INTEGER        NOT NULL,
    employment_type     VARCHAR(20)    NOT NULL,
    existing_emis       DOUBLE PRECISION NOT NULL DEFAULT 0,
    age                 INTEGER        NOT NULL,
    created_at          TIMESTAMPTZ    NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_loan_applications_username
    ON loan_applications (username);

CREATE INDEX IF NOT EXISTS idx_loan_applications_username_created
    ON loan_applications (username, created_at DESC);
