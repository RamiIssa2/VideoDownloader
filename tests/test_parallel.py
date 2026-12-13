"""Several downloads at the same time."""

from app.core.manager import QUEUED, Activity
from app.core.models import RecordState
from app.core.models import Progress
from tests.test_downloads_list import URL, World, nothing  # noqa: F401
from tests.test_downloads_list import world  # noqa: F401  (the fixture)

OTHER = "https://other.example.org/v?v=2"
THIRD = "https://third.example.net/v?v=3"
FOURTH = "https://fourth.example.com/v?v=4"


def run(world, job):
    return world.manager.finish(job(), record_id=job.record_id)


def next_job(world):
    return world.manager.next_job(nothing, nothing)


def test_one_at_a_time_is_the_default(world):
    first = world.add("stop", name="one", url=URL)
    assert callable(first)
    assert world.add("ok", name="two", url=OTHER) is QUEUED
    assert world.manager.running_ids == [first.record_id]


def test_two_run_together_and_the_third_waits(world):
    world.settings.parallel_downloads = 2
    a = world.add("stop", name="one", url=URL)
    b = world.add("stop", name="two", url=OTHER)
    assert callable(a) and callable(b)
    assert sorted(world.manager.running_ids) == sorted([a.record_id, b.record_id])
    assert world.add("ok", name="three", url=THIRD) is QUEUED
    assert not world.manager.has_slot()


def test_a_finished_download_frees_a_place_for_the_next(world):
    world.settings.parallel_downloads = 2
    a = world.add("stop", name="one", url=URL)
    world.add("stop", name="two", url=OTHER)
    world.add("ok", name="three", url=THIRD)
    assert next_job(world) is None
    run(world, a)
    job = next_job(world)
    assert job is not None and job.record_id not in (a.record_id,)
    assert len(world.manager.running) == 2


def test_raising_the_number_lets_waiting_ones_start(world):
    world.add("stop", name="one", url=URL)
    world.add("ok", name="two", url=OTHER)
    assert next_job(world) is None
    world.settings.parallel_downloads = 3
    assert next_job(world) is not None
    assert len(world.manager.running) == 2


def test_lowering_the_number_stops_nothing(world):
    world.settings.parallel_downloads = 3
    world.add("stop", name="one", url=URL)
    world.add("stop", name="two", url=OTHER)
    world.add("stop", name="three", url=THIRD)
    world.settings.parallel_downloads = 1
    assert len(world.manager.running) == 3
    assert world.add("ok", name="four", url=FOURTH) is QUEUED


def test_progress_belongs_to_its_own_download(world):
    world.settings.parallel_downloads = 2
    a = world.add("stop", name="one", url=URL)
    b = world.add("stop", name="two", url=OTHER)
    world.manager.on_progress(Progress(1000, 4000, 500.0, 6), a.record_id)
    world.manager.on_progress(Progress(2000, 8000, 700.0, 9), b.record_id)
    run_a = world.manager.running[a.record_id]
    run_b = world.manager.running[b.record_id]
    assert (run_a.speed, run_a.eta) == (500.0, 6)
    assert (run_b.speed, run_b.eta) == (700.0, 9)
    assert world.manager.total_speed == 1200.0
    assert run_a.activity is Activity.DOWNLOADING


def test_pause_queue_pauses_every_running_download(world):
    world.settings.parallel_downloads = 2
    a = world.add("stop", name="one", url=URL)
    b = world.add("stop", name="two", url=OTHER)
    world.manager.pause_queue()
    for job in (a, b):
        assert world.manager.running[job.record_id].activity is Activity.PAUSING


def test_cancel_and_finish_touch_only_one_download(world):
    world.settings.parallel_downloads = 2
    a = world.add("stop", name="one", url=URL)
    b = world.add("stop", name="two", url=OTHER)
    run(world, a)
    assert world.manager.running_ids == [b.record_id]
    assert world.manager.get(a.record_id).state is not RecordState.ERROR


def test_close_accepts_the_outcomes_of_several_downloads(world):
    world.settings.parallel_downloads = 2
    a = world.add("stop", name="one", url=URL)
    b = world.add("stop", name="two", url=OTHER)
    world.manager.request_stop_for_close()
    world.manager.close({a.record_id: a(), b.record_id: None})


def test_pause_queue_then_resume_starts_both_again(world):
    world.settings.parallel_downloads = 2
    a = world.add("stop", name="one", url=URL)
    b = world.add("stop", name="two", url=URL)
    world.manager.pause_queue()
    world.site.script = ["stop"]
    run(world, a)
    world.site.script = ["stop"]
    run(world, b)
    assert sorted(world.manager.queue) == sorted([a.record_id, b.record_id])
    world.now += 40
    world.manager.resume_queue()
    first = next_job(world)
    second = next_job(world)
    assert first is not None and second is not None


def test_queue_paused_rows_say_paused_and_can_start_one_by_one(world):
    from app.core.table_view import Action, build_row
    world.settings.parallel_downloads = 2
    a = world.add("stop", name="one", url=URL)
    b = world.add("stop", name="two", url=URL)
    world.manager.pause_queue()
    world.site.script = ["stop"]
    run(world, a)
    world.site.script = ["stop"]
    run(world, b)
    row = build_row(world.manager.get(a.record_id), world.manager, False)
    assert row.status == "Paused" and row.second is Action.RESUME
    job = world.manager.resume(b.record_id, nothing, nothing)
    assert callable(job) and world.manager.running_ids == [b.record_id]
    assert a.record_id in world.manager.queue
    world.manager.resume_queue()      # no wait: the other one starts at once
    assert next_job(world) is not None
