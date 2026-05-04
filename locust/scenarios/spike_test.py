"""
Spike load test shape.

# THRESHOLD: p95 < 500ms, error_rate < 1%, RPS > 50

Timeline (seconds → user count):
   0 –  20 s : ramp 0 → 10  (warm-up)
  20 –  40 s : hold at 10   (steady baseline)
  40 –  50 s : spike 10 → 100  (stress spike)
  50 –  60 s : ramp 100 → 10   (recovery)

Run:
  locust -f locust/scenarios/spike_test.py --host http://localhost:8000
"""
from locust import LoadTestShape


class SpikeTestShape(LoadTestShape):
    """
    Custom spike shape: ramp, hold, spike, recover.
    Each stage is a tuple of (end_time_seconds, target_users, spawn_rate).
    """

    stages = [
        {"end": 20,  "users": 10,  "spawn_rate": 1},   # ramp 0 → 10
        {"end": 40,  "users": 10,  "spawn_rate": 1},   # hold at 10
        {"end": 50,  "users": 100, "spawn_rate": 20},  # spike to 100
        {"end": 60,  "users": 10,  "spawn_rate": 10},  # recover to 10
    ]

    def tick(self):
        run_time = self.get_run_time()
        for stage in self.stages:
            if run_time <= stage["end"]:
                return stage["users"], stage["spawn_rate"]
        return None  # stop after final stage
