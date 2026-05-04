"""
Locust load test file for the Loan Eligibility Service.

# THRESHOLD: p95 < 500ms, error_rate < 1%, RPS > 50

Run:
  locust -f locust/locustfile.py --host http://localhost:8000
  # or headless:
  locust -f locust/locustfile.py --config locust/locust.conf
"""
import uuid

from faker import Faker
from locust import HttpUser, between, task

fake = Faker()
API_KEY = "dev-api-key-change-in-prod"


def _make_payload() -> dict:
    annual_income = float(fake.random_int(400_000, 1_000_000))
    return {
        "username": f"perf_{fake.user_name()}_{fake.random_int(1000, 9999)}",
        "loan_id": str(uuid.uuid4()),
        "cibil_score": fake.random_int(700, 850),
        "annual_income": annual_income,
        "loan_amount": round(annual_income * 0.3, 2),  # LTV safely below 40%
        "loan_tenure_months": fake.random_int(12, 120),
        "employment_type": fake.random_element(["SALARIED", "SELF_EMPLOYED"]),
        "existing_emis": float(fake.random_int(0, 5_000)),
        "age": fake.random_int(25, 55),
    }


class LoanEligibilityUser(HttpUser):
    """
    Simulates a mixed workload of upstream loan originators and
    downstream eligibility consumers.

    Weight distribution (sum = 11):
      process_loan          3  — upstream originators pushing applications
      check_eligibility     5  — eligibility checks (most common)
      get_cached_eligibility 2 — cached reads after first evaluation
      health_check          1  — background infra monitoring
    """

    wait_time = between(0.5, 2)

    # Username seeded in on_start; shared across tasks for this user session.
    _seeded_username: str = ""

    def on_start(self):
        """Seed one valid application so eligibility tasks always have data."""
        payload = _make_payload()
        self._seeded_username = payload["username"]
        resp = self.client.post(
            "/process",
            json=payload,
            headers={"X-API-Key": API_KEY},
            name="[seed] POST /process",
        )
        if resp.status_code not in (201, 409):
            self._seeded_username = ""

    # ── Tasks ─────────────────────────────────────────────────────────────────

    @task(3)
    def process_loan(self):
        """POST /process — simulate a new loan application arriving."""
        payload = _make_payload()
        with self.client.post(
            "/process",
            json=payload,
            headers={"X-API-Key": API_KEY},
            name="POST /process",
            catch_response=True,
        ) as resp:
            if resp.status_code == 201:
                resp.success()
            elif resp.status_code == 409:
                resp.success()  # duplicate is a valid business outcome
            else:
                resp.failure(f"Unexpected status {resp.status_code}: {resp.text}")

    @task(5)
    def check_eligibility(self):
        """POST /eligibility — most frequent operation."""
        if not self._seeded_username:
            return
        with self.client.post(
            "/eligibility",
            json={"username": self._seeded_username},
            headers={"X-API-Key": API_KEY},
            name="POST /eligibility",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                resp.success()
            elif resp.status_code == 404:
                resp.success()  # race between seed and task
            else:
                resp.failure(f"Unexpected status {resp.status_code}: {resp.text}")

    @task(2)
    def get_cached_eligibility(self):
        """GET /eligibility/{username} — expects cached response."""
        if not self._seeded_username:
            return
        with self.client.get(
            f"/eligibility/{self._seeded_username}",
            headers={"X-API-Key": API_KEY},
            name="GET /eligibility/{username}",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                resp.success()
            elif resp.status_code == 404:
                resp.success()  # acceptable transient state
            else:
                resp.failure(f"Unexpected status {resp.status_code}: {resp.text}")

    @task(1)
    def health_check(self):
        """GET /health — infrastructure monitoring probe."""
        with self.client.get(
            "/health",
            name="GET /health",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                resp.success()
            else:
                resp.failure(f"Health check failed: {resp.status_code}")
