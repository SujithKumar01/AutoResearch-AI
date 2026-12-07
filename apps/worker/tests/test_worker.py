from autoresearch_core.context import request_id_var
from autoresearch_worker.celery_app import QUEUES, celery_app
from autoresearch_worker.tasks import ping


def test_queues_and_routing() -> None:
    conf = celery_app.conf
    assert {q.name for q in conf.task_queues} == set(QUEUES)
    router = celery_app.amqp.router
    assert router.route({}, "engine.execute")["queue"].name == "ml"
    assert router.route({}, "agent.advance")["queue"].name == "agent"
    assert router.route({}, "dataset.validate_profile")["queue"].name == "default"
    assert router.route({}, "system.ping")["queue"].name == "default"


def test_reliability_settings() -> None:
    conf = celery_app.conf
    assert conf.task_acks_late is True
    assert conf.task_reject_on_worker_lost is True
    assert conf.worker_prefetch_multiplier == 1
    assert conf.accept_content == ["json"]  # no pickle
    assert conf.task_soft_time_limit < conf.task_time_limit


def test_ping_runs_and_binds_request_id() -> None:
    result = ping.apply(headers={"request_id": "rid-worker-1"})
    assert result.successful()
    assert result.get()["pong"] == "ok"
    assert request_id_var.get() == "rid-worker-1"


def test_api_producer_routes_like_the_workers() -> None:
    """Regression: the API's producer once sent jobs to Celery's built-in 'celery' queue, which no worker reads."""
    from autoresearch_core.jobs import producer

    for name in ("dataset.validate_profile", "engine.execute", "agent.advance", "system.ping"):
        assert (
            producer().amqp.router.route({}, name)["queue"].name == celery_app.amqp.router.route({}, name)["queue"].name
        )
