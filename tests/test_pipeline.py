"""Ranking, filtering, change-detection, and blog-write tests."""

from pathlib import Path

import pytest

from ipo_watch.models import Ipo, ReviewVideo
from ipo_watch.pipeline import THRESHOLD_PCT, _change_key, rank, write_blog_posts


def _ipo(name, pct, review=0.0, status="Open", ipo_type="Mainboard"):
    """Open mainboard IPO by default (the only kind that ranks)."""
    i = Ipo(name=name, gmp_pct=pct, status=status, ipo_type=ipo_type)
    i.review_score = review
    return i


def test_rank_filters_below_threshold():
    ipos = [_ipo("A", 12.0), _ipo("B", 5.0), _ipo("C", 4.9), _ipo("D", None)]
    names = [p.name for p in rank(ipos)]
    assert "A" in names
    assert "B" not in names  # 5.0 is NOT > 5
    assert "C" not in names
    assert "D" not in names


def test_rank_open_only():
    ipos = [
        _ipo("OpenOne", 20.0, status="Open"),
        _ipo("Upcoming", 40.0, status="Upcoming"),
        _ipo("Closed", 35.0, status="Closed"),
        _ipo("Listed", 50.0, status="Listed"),
    ]
    names = [p.name for p in rank(ipos)]
    assert names == ["OpenOne"]  # only the OPEN one, despite lower GMP


def test_rank_no_sme():
    ipos = [
        _ipo("Main", 15.0, ipo_type="Mainboard"),
        _ipo("SmeHigh", 90.0, ipo_type="NSE SME"),
        _ipo("SmeHigh2", 80.0, ipo_type="BSE SME"),
    ]
    names = [p.name for p in rank(ipos)]
    assert names == ["Main"]  # SME excluded even at 90% GMP


def test_rank_sorts_by_gmp_then_review():
    ipos = [_ipo("low", 10.0, 0.9), _ipo("high", 30.0, 0.1), _ipo("mid", 20.0, 0.5)]
    assert [p.name for p in rank(ipos)] == ["high", "mid", "low"]


def test_rank_review_score_is_tiebreaker():
    ipos = [_ipo("x", 15.0, 0.2), _ipo("y", 15.0, 0.8)]
    assert [p.name for p in rank(ipos)] == ["y", "x"]


def test_change_key_detects_change():
    a = [_ipo("A", 12.0), _ipo("B", 8.0)]
    b = [_ipo("A", 12.0), _ipo("B", 8.0)]
    c = [_ipo("A", 12.0), _ipo("B", 9.0)]
    assert _change_key(a) == _change_key(b)
    assert _change_key(a) != _change_key(c)


def test_write_blog_posts(tmp_path: Path):
    ipo = _ipo("Dhoot Transmission", 28.1, 0.7)
    ipo.gmp = 245
    ipo.price_band = "829-871"
    ipo.summary = "Test summary."
    ipo.videos = [ReviewVideo(title="Dhoot IPO review", url="https://youtu.be/x", channel="ch", views=1000)]
    n = write_blog_posts([ipo], tmp_path)
    assert n == 1
    md = (tmp_path / "dhoot-transmission.md").read_text(encoding="utf-8")
    assert "Dhoot Transmission" in md
    assert "gmp_pct: 28.1" in md
    assert "Test summary." in md
    assert "youtu.be/x" in md


@pytest.mark.parametrize('relative', ['latest.json', 'history/2026-12-24.json'])
def test_snapshot_failed_write_preserves_complete_file(tmp_path, monkeypatch, relative):
    from ipo_watch.models import Snapshot
    from ipo_watch.pipeline import write_snapshot

    snap = Snapshot(generated_at='2026-12-24T00:00:00+00:00', source='original')
    write_snapshot(snap, tmp_path)
    target = tmp_path / relative
    previous = target.read_text(encoding='utf-8')
    original_write = Path.write_text

    def fail_write(path, text, *args, **kwargs):
        if path.parent == target.parent:
            original_write(path, text[:12], *args, **kwargs)
            raise OSError('synthetic partial write')
        return original_write(path, text, *args, **kwargs)

    monkeypatch.setattr(Path, 'write_text', fail_write)
    snap.source = 'replacement'
    with pytest.raises(OSError, match='synthetic partial write'):
        write_snapshot(snap, tmp_path)
    assert target.read_text(encoding='utf-8') == previous
    assert not list(target.parent.glob('*.tmp'))


@pytest.mark.parametrize('first_notify', [True, False])
def test_notifications_retry_only_unacknowledged_channels(tmp_path, monkeypatch, first_notify):
    from ipo_watch import pipeline
    from ipo_watch.notify import channels

    monkeypatch.setattr(pipeline, 'scrape_first_available', lambda: ('fixture', [_ipo('Synthetic IPO', 12.0)]))
    monkeypatch.setattr(pipeline, 'enrich_subscription', lambda picks: None)
    calls = {'telegram': 0, 'ntfy': 0}

    def telegram(messages):
        calls['telegram'] += 1
        return calls['telegram'] > 1

    def ntfy(text):
        calls['ntfy'] += 1
        return True

    monkeypatch.setattr(channels, 'send_telegram', telegram)
    monkeypatch.setattr(channels, 'send_ntfy', ntfy)
    kwargs = dict(data_dir=tmp_path, with_reviews=False, with_llm=False)
    pipeline.run(**kwargs, with_notify=first_notify)
    pipeline.run(**kwargs)
    if not first_notify:
        pipeline.run(**kwargs)
    assert calls == {'telegram': 2, 'ntfy': 1}
    pipeline.run(**kwargs)
    assert calls == {'telegram': 2, 'ntfy': 1}


def test_no_notify_preserves_acknowledged_state(tmp_path, monkeypatch):
    from ipo_watch import pipeline
    from ipo_watch.notify import channels

    ipo = _ipo('Synthetic IPO', 12.0)
    monkeypatch.setattr(pipeline, 'scrape_first_available', lambda: ('fixture', [ipo]))
    monkeypatch.setattr(pipeline, 'enrich_subscription', lambda picks: None)
    sent = []
    monkeypatch.setattr(channels, 'send_telegram', lambda messages: sent.append('telegram') or True)
    monkeypatch.setattr(channels, 'send_ntfy', lambda text: sent.append('ntfy') or True)
    kwargs = dict(data_dir=tmp_path, with_reviews=False, with_llm=False)
    pipeline.run(**kwargs)
    state = tmp_path / 'notification-state.json'
    previous = state.read_text(encoding='utf-8')
    ipo.gmp_pct = 18.0
    pipeline.run(**kwargs, with_notify=False)
    assert state.read_text(encoding='utf-8') == previous
    pipeline.run(**kwargs)
    assert sent == ['telegram', 'ntfy', 'telegram', 'ntfy']


@pytest.mark.parametrize('state', [None, 'not json', '[]'])
def test_legacy_snapshot_does_not_acknowledge_delivery(tmp_path, monkeypatch, state):
    from ipo_watch import pipeline
    from ipo_watch.models import Snapshot
    from ipo_watch.notify import channels

    ipo = _ipo('Synthetic IPO', 12.0)
    pipeline.write_snapshot(Snapshot(picks=[ipo]), tmp_path)
    if state is not None:
        (tmp_path / 'notification-state.json').write_text(state, encoding='utf-8')
    monkeypatch.setattr(pipeline, 'scrape_first_available', lambda: ('fixture', [ipo]))
    monkeypatch.setattr(pipeline, 'enrich_subscription', lambda picks: None)
    sent = []
    monkeypatch.setattr(channels, 'send_telegram', lambda messages: sent.append('telegram') or True)
    monkeypatch.setattr(channels, 'send_ntfy', lambda text: sent.append('ntfy') or True)
    _, changed = pipeline.run(tmp_path, with_reviews=False, with_llm=False)
    assert changed is False
    assert sent == ['telegram', 'ntfy']


def test_acknowledgment_write_failure_preserves_state_and_retries(tmp_path, monkeypatch):
    from ipo_watch import pipeline
    from ipo_watch.notify import channels

    ipo = _ipo('Synthetic IPO', 12.0)
    monkeypatch.setattr(pipeline, 'scrape_first_available', lambda: ('fixture', [ipo]))
    monkeypatch.setattr(pipeline, 'enrich_subscription', lambda picks: None)
    sent = []
    monkeypatch.setattr(channels, 'send_telegram', lambda messages: sent.append('telegram') or True)
    monkeypatch.setattr(channels, 'send_ntfy', lambda text: sent.append('ntfy') or True)
    kwargs = dict(data_dir=tmp_path, with_reviews=False, with_llm=False)
    pipeline.run(**kwargs)
    target = tmp_path / 'notification-state.json'
    previous = target.read_text(encoding='utf-8')
    original_write = Path.write_text

    def fail_write(path, text, *args, **kwargs):
        if 'notification-state.json' in path.name:
            original_write(path, text[:12], *args, **kwargs)
            raise OSError('synthetic acknowledgment write failure')
        return original_write(path, text, *args, **kwargs)

    ipo.gmp_pct = 18.0
    with monkeypatch.context() as patch:
        patch.setattr(Path, 'write_text', fail_write)
        with pytest.raises(OSError, match='synthetic acknowledgment write failure'):
            pipeline.run(**kwargs)
    assert target.read_text(encoding='utf-8') == previous
    assert not list(tmp_path.glob('*.tmp'))
    pipeline.run(**kwargs)
    assert sent == ['telegram', 'ntfy'] * 3


def test_threshold_is_five():
    assert THRESHOLD_PCT == 5.0
