
import logging
import traceback
from celery import shared_task
from celery.exceptions import MaxRetriesExceededError
from .rate_limiter import default_limiter

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    max_retries=3,
    # acks_late=True ensures the message is NOT acknowledged until the task
    # completes. Combined with reject_on_worker_lost=True, if the worker is
    # SIGKILL'd mid-run, Celery requeues the task instead of losing it.
    acks_late=True,
    reject_on_worker_lost=True,
    name='process_job',
)
def process_job(self, job_id: str, payload: dict, raise_on_failure: bool = False):
    """
    Rate-limited job processor.

    SIGKILL behaviour:
    With acks_late=True + reject_on_worker_lost=True:
    - The broker (Redis) holds the UNACKED message.
    - When the worker dies, the broker marks the message as NACKED.
    - The task is requeued and picked up by another worker.
    - Without acks_late, the message is acked on receipt and LOST on SIGKILL.
    """
    identifier = payload.get('queue_key', 'default')

    # Rate limiting gate
    if not default_limiter.is_allowed(identifier):
        logger.warning(f'Rate limit hit for {identifier}. Retrying job {job_id}.')
        raise self.retry(
            countdown=2 ** self.request.retries,  # exponential backoff
            exc=Exception(f'Rate limit exceeded for {identifier}'),
        )

    try:
        # Simulate work
        if raise_on_failure or payload.get('should_fail'):
            raise ValueError(f'Intentional failure for job {job_id}')
        logger.info(f'Processed job {job_id} successfully')
        return {'status': 'ok', 'job_id': job_id}
    except ValueError as exc:
        try:
            raise self.retry(
                countdown=2 ** self.request.retries,
                exc=exc,
                max_retries=3,
            )
        except MaxRetriesExceededError:
            _send_to_dead_letter(self.request.id, 'process_job', exc, [job_id, payload])
            raise


def _send_to_dead_letter(task_id, task_name, exc, args):
    """Persist permanently-failed jobs to the dead-letter store."""
    import django
    django.setup() if not django.conf.settings.configured else None
    try:
        from .models import FailedJob
        FailedJob.objects.create(
            task_id=str(task_id),
            task_name=task_name,
            args=args,
            exception=str(exc),
            traceback=traceback.format_exc(),
        )
        logger.error(f'Job {task_id} permanently failed. Saved to dead-letter store.')
    except Exception as e:
        logger.critical(f'Could not save to dead-letter store: {e}')
