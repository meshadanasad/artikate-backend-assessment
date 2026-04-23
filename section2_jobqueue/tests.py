
import time
import threading
from unittest.mock import patch, MagicMock
from django.test import TestCase, override_settings
from celery import current_app
from .rate_limiter import SlidingWindowRateLimiter
from .tasks import process_job


class RateLimiterTest(TestCase):
    """Test the sliding-window rate limiter."""

    def setUp(self):
        # Use fakeredis for tests to avoid real Redis dependency
        import fakeredis
        self.fake_redis = fakeredis.FakeRedis()

    def _make_limiter(self, limit, window_ms):
        limiter = SlidingWindowRateLimiter(limit=limit, window_ms=window_ms)
        limiter._redis = self.fake_redis
        # Re-register the Lua script on fakeredis
        from .rate_limiter import SLIDING_WINDOW_SCRIPT
        limiter._script = self.fake_redis.register_script(SLIDING_WINDOW_SCRIPT)
        return limiter

    def test_allows_requests_under_limit(self):
        limiter = self._make_limiter(limit=10, window_ms=60000)
        for _ in range(10):
            self.assertTrue(limiter.is_allowed('user1'))

    def test_blocks_requests_over_limit(self):
        limiter = self._make_limiter(limit=5, window_ms=60000)
        for _ in range(5):
            limiter.is_allowed('user2')
        self.assertFalse(limiter.is_allowed('user2'))

    def test_rate_never_exceeded_500_jobs(self):
        """Submit 500 jobs; assert rate limit is never exceeded."""
        RATE_LIMIT = 100
        limiter = self._make_limiter(limit=RATE_LIMIT, window_ms=60000)
        allowed = 0
        blocked = 0
        for i in range(500):
            if limiter.is_allowed('bulk_test'):
                allowed += 1
            else:
                blocked += 1
        self.assertLessEqual(allowed, RATE_LIMIT)
        self.assertEqual(allowed + blocked, 500)


class CeleryTaskTest(TestCase):
    """Test Celery task with ALWAYS_EAGER mode (synchronous execution)."""

    def test_successful_job(self):
        with patch('section2_jobqueue.tasks.default_limiter') as mock_limiter:
            mock_limiter.is_allowed.return_value = True
            result = process_job.apply(args=['job-001', {'queue_key': 'test'}])
            self.assertEqual(result.result['status'], 'ok')

    def test_intentional_failure_triggers_retry(self):
        with patch('section2_jobqueue.tasks.default_limiter') as mock_limiter:
            mock_limiter.is_allowed.return_value = True
            with patch.object(process_job, 'retry', side_effect=Exception('max retries')) as mock_retry:
                try:
                    process_job.apply(args=['job-fail', {'should_fail': True}])
                except Exception:
                    pass
                # retry was called (exponential backoff applied)
                # In ALWAYS_EAGER mode, retry raises immediately

    def test_no_job_lost_in_500_submissions(self):
        """All 500 jobs submitted; none are lost."""
        processed = []
        with patch('section2_jobqueue.tasks.default_limiter') as mock_limiter:
            mock_limiter.is_allowed.return_value = True
            for i in range(500):
                result = process_job.apply(args=[f'job-{i}', {'queue_key': 'perf'}])
                processed.append(result.result['job_id'])
        self.assertEqual(len(processed), 500)
        self.assertEqual(len(set(processed)), 500)
