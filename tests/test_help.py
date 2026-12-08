from app.infra.settings import Settings
from app.ui.help_content import GUIDE, HELP, KINDS


def test_guide_seen_survives_reset(tmp_path):
    s = Settings(tmp_path / "s.json")
    assert not s.guide_seen
    s.guide_seen = True
    s.auto_update_check = True
    s.reset()
    assert s.guide_seen and not s.auto_update_check


def test_reset_without_guide_seen_stays_unseen(tmp_path):
    s = Settings(tmp_path / "s.json")
    s.auto_update_check = True
    s.reset()
    assert not s.guide_seen


def test_texts_are_well_formed():
    titles = [t for t, _ in HELP]
    assert len(titles) == len(set(titles))
    assert all(text.strip() for _, text in HELP)
    screens = ("downloads", "new", "playlist", "question")
    for section in GUIDE:
        assert section.title and section.steps
        for step in section.steps:
            assert step.title and step.text
            assert step.screen in screens
            assert step.pointer in KINDS
            for mark in step.marks:
                assert mark.label and mark.pointer in KINDS
