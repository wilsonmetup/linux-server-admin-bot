"""
An alert is told when it starts and when it ends, and only if the change lasts.
"""
import pytest

from bot.services import AlertManager
from config.constants import AlertType


@pytest.fixture
def manager():
    return AlertManager(cpu_threshold=80, memory_threshold=80, disk_threshold=90, confirm_checks=2)


def _feed(manager, *values, alert_type=AlertType.MEMORY):
    return [manager.check(alert_type, value) for value in values]


def test_one_message_at_the_start_and_one_at_the_end(manager):
    changes = _feed(manager, 50, 91, 92, 96, 93, 95, 70, 60, 50)

    told = [(i, c.resolved is not None) for i, c in enumerate(changes) if c]
    assert told == [(2, False), (7, True)]


def test_a_single_peak_is_not_told(manager):
    assert _feed(manager, 95, 50, 95, 50, 95, 50) == [None] * 6


def test_a_single_good_reading_does_not_close_the_alert(manager):
    _feed(manager, 91, 92)

    assert _feed(manager, 70, 91, 70, 91) == [None] * 4
    assert [a.alert_type for a in manager.active()] == [AlertType.MEMORY]


def test_the_threshold_itself_is_not_an_alert(manager):
    assert _feed(manager, 80, 80, 80) == [None] * 3


def test_active_alerts_show_the_latest_value_and_disappear_when_over(manager):
    _feed(manager, 91, 92, 97)
    assert [(a.percent, a.threshold) for a in manager.active()] == [(97, 80)]

    _feed(manager, 10, 10)
    assert manager.active() == []


def test_metrics_do_not_influence_each_other(manager):
    assert manager.check(AlertType.CPU, 99) is None
    assert manager.check(AlertType.DISK, 99) is None
    assert manager.check(AlertType.CPU, 99).alert_type == AlertType.CPU
    assert manager.check(AlertType.MEMORY, 10) is None


def test_the_alert_dates_from_the_first_high_reading(manager):
    manager.check(AlertType.CPU, 99)
    first = manager._pending[(AlertType.CPU, "")][1]

    assert manager.check(AlertType.CPU, 99).since == first
