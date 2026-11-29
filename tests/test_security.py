import unittest

from src.api.security import RateLimiter, client_ip


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class RateLimiterTests(unittest.TestCase):
    def test_blocks_after_limit_and_recovers_after_window(self):
        clock = Clock()
        rl = RateLimiter(limit=3, window=60, clock=clock)
        self.assertTrue(all(rl.allow("a") for _ in range(3)))
        self.assertFalse(rl.allow("a"))
        self.assertGreaterEqual(rl.retry_after("a"), 1)
        clock.t = 61
        self.assertTrue(rl.allow("a"))

    def test_clients_are_independent(self):
        rl = RateLimiter(limit=1, window=60, clock=Clock())
        self.assertTrue(rl.allow("a"))
        self.assertTrue(rl.allow("b"))
        self.assertFalse(rl.allow("a"))

    def test_zero_limit_disables_limiting(self):
        rl = RateLimiter(limit=0)
        self.assertTrue(all(rl.allow("a") for _ in range(100)))

    def test_client_ip_prefers_forwarded_header(self):
        self.assertEqual(client_ip("203.0.113.9, 10.0.0.1", "10.0.0.2"), "203.0.113.9")
        self.assertEqual(client_ip(None, "10.0.0.2"), "10.0.0.2")
        self.assertEqual(client_ip(None, None), "unknown")


if __name__ == "__main__":
    unittest.main()
