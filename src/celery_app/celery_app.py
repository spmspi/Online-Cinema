from datetime import timedelta

from celery import Celery

celery_app = Celery(
    "cinema_worker",
    broker="redis://redis:6379/0",
    backend="redis://redis:6379/0",
    include=["src.celery_app.tasks"],
)


celery_app.conf.beat_schedule = {
    "send-daily-digest-every-morning": {
        "task": "src.celery_app.tasks.cleanup_tokens_task_async",
        "schedule": timedelta(hours=24),
    },
    "check-expired-orders": {
        "task": "src.celery_app.tasks.check_status_order_task_async",
        "schedule": timedelta(hours=24),
    },
}
celery_app.conf.timezone = "UTC"
