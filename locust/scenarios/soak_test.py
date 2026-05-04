"""
Soak (endurance) test shape.

# THRESHOLD: p95 < 500ms, error_rate < 1%, RPS > 50

Keeps 20 users running for 300 seconds to detect memory leaks,
connection pool exhaustion, and gradual performance degradation.

Run:
  locust -f locust/scenarios/soak_test.py --host http://localhost:8000
"""
from locust import LoadTestShape


class SoakTestShape(LoadTestShape):
    """
    Holds a constant user count (20) for 300 seconds (5 minutes).
    Use this to detect:
      - Gradual memory growth (heap / connection leaks)
      - Cache eviction behaviour under sustained load
      - Postgres connection pool exhaustion
    """

    TARGET_USERS = 20
    SPAWN_RATE = 2     # ramp to TARGET_USERS in 10 s
    DURATION = 300     # hold for 5 minutes

    def tick(self):
        run_time = self.get_run_time()
        if run_time < self.DURATION:
            return self.TARGET_USERS, self.SPAWN_RATE
        return None  # stop
