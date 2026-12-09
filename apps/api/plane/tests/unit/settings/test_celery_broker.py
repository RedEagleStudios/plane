# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Unit tests for the Celery broker selection."""

import pytest

from plane.settings.common import _celery_broker_url


@pytest.mark.unit
class TestCeleryBrokerUrl:
    def test_celery_broker_url_wins_over_amqp_url(self):
        environ = {"CELERY_BROKER_URL": "redis://redis:6379/1", "AMQP_URL": "amqp://u:p@mq:5672/plane"}
        assert _celery_broker_url(environ) == "redis://redis:6379/1"

    def test_empty_celery_broker_url_falls_back_to_amqp_url(self):
        environ = {"CELERY_BROKER_URL": "", "AMQP_URL": "amqp://u:p@mq:5672/plane"}
        assert _celery_broker_url(environ) == "amqp://u:p@mq:5672/plane"

    def test_rabbitmq_parts_when_no_url_is_set(self):
        environ = {
            "RABBITMQ_USER": "plane",
            "RABBITMQ_PASSWORD": "secret",
            "RABBITMQ_HOST": "mq",
            "RABBITMQ_PORT": "5673",
            "RABBITMQ_VHOST": "plane",
        }
        assert _celery_broker_url(environ) == "amqp://plane:secret@mq:5673/plane"

    def test_rabbitmq_defaults(self):
        assert _celery_broker_url({}) == "amqp://guest:guest@localhost:5672//"
