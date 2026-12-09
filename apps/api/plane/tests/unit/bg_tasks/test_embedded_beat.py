# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Unit tests for running celery beat as a thread of the worker."""

import threading
import time
from unittest.mock import MagicMock

import pytest

from plane import celery as plane_celery
from plane.celery import EmbeddedBeat, _BeatThread


def _fake_service_class(start_behaviours):
    """Service stand-in whose n-th start() runs start_behaviours[n] (the last one repeats)."""

    class FakeService:
        instances = []

        def __init__(self, app, scheduler_cls=None):
            self.scheduler_cls = scheduler_cls
            self.stopped = threading.Event()
            self.started = threading.Event()
            FakeService.instances.append(self)

        def start(self):
            self.started.set()
            index = min(len(FakeService.instances), len(start_behaviours)) - 1
            start_behaviours[index](self)

        def stop(self, wait=False):
            self.stopped.set()

    return FakeService


def _crash(service):
    raise RuntimeError("scheduler failed")


def _run_until_stopped(service):
    service.stopped.wait(5)


@pytest.fixture
def celery_app():
    app = MagicMock()
    app.conf.beat_scheduler = "django_celery_beat.schedulers.DatabaseScheduler"
    return app


@pytest.mark.unit
class TestEmbeddedBeatStep:
    @pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes"])
    def test_enabled_by_truthy_env(self, monkeypatch, value):
        monkeypatch.setenv("CELERY_EMBED_BEAT", value)
        assert EmbeddedBeat(MagicMock()).enabled is True

    @pytest.mark.parametrize("value", ["", "0", "false", "no"])
    def test_disabled_by_other_env_values(self, monkeypatch, value):
        monkeypatch.setenv("CELERY_EMBED_BEAT", value)
        assert EmbeddedBeat(MagicMock()).enabled is False

    def test_disabled_when_unset(self, monkeypatch):
        monkeypatch.delenv("CELERY_EMBED_BEAT", raising=False)
        assert EmbeddedBeat(MagicMock()).enabled is False

    def test_registered_on_the_worker_blueprint(self):
        assert EmbeddedBeat in plane_celery.app.steps["worker"]


@pytest.mark.unit
class TestBeatThread:
    def test_runs_the_configured_scheduler(self, monkeypatch, celery_app):
        service_cls = _fake_service_class([_run_until_stopped])
        monkeypatch.setattr(plane_celery.beat, "Service", service_cls)

        thread = _BeatThread(celery_app)
        thread.start()
        assert _wait_for(lambda: service_cls.instances and service_cls.instances[0].started.is_set())
        thread.stop()

        assert not thread.is_alive()
        assert service_cls.instances[0].scheduler_cls == celery_app.conf.beat_scheduler
        assert service_cls.instances[0].stopped.is_set()

    def test_restarts_after_a_crash(self, monkeypatch, celery_app):
        service_cls = _fake_service_class([_crash, _run_until_stopped])
        monkeypatch.setattr(plane_celery.beat, "Service", service_cls)
        monkeypatch.setattr(_BeatThread, "RESTART_DELAY_SECONDS", 0.01)

        thread = _BeatThread(celery_app)
        thread.start()
        assert _wait_for(lambda: len(service_cls.instances) == 2 and service_cls.instances[1].started.is_set())
        thread.stop()

        assert not thread.is_alive()
        assert len(service_cls.instances) == 2

    def test_stop_during_restart_wait_ends_the_thread(self, monkeypatch, celery_app):
        service_cls = _fake_service_class([_crash])
        monkeypatch.setattr(plane_celery.beat, "Service", service_cls)
        monkeypatch.setattr(_BeatThread, "RESTART_DELAY_SECONDS", 60)

        thread = _BeatThread(celery_app)
        thread.start()
        assert _wait_for(lambda: service_cls.instances and service_cls.instances[0].started.is_set())
        thread.stop()

        assert not thread.is_alive()
        assert len(service_cls.instances) == 1


def _wait_for(condition, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return bool(condition())
