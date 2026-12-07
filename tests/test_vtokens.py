"""Transcript token source for sessions.csv (synthetic jsonl only)."""
import json
from pathlib import Path

from harness import analyze, report
from test_analyze import session, wjson
from test_report import TOKEN_HEAD, _section, _sessions, make_repo

COLS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")


def usage(i, c, r, o):
    return {"input_tokens": i, "cache_creation_input_tokens": c, "cache_read_input_tokens": r,
            "output_tokens": o}


def line(mid, u):
    return json.dumps({"type": "assistant", "message": {"id": mid, "usage": u}})


def transcript(sd: Path, rel: str, lines: list[str]) -> None:
    d = sd / rel / "proj"
    d.mkdir(parents=True, exist_ok=True)
    (d / "x.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def sd_of(tmp_path):
    return tmp_path / "runs" / "clsdd" / "1" / "SPEC-001"


def test_duplicate_message_ids_counted_once(tmp_path):
    f = tmp_path / "a.jsonl"
    g = tmp_path / "b.jsonl"
    f.write_text("\n".join([line("m1", usage(1, 2, 3, 4)), line("m1", usage(1, 2, 3, 4)),
                            "not json", json.dumps({"type": "user"}),
                            line("m2", usage(10, 20, 30, 40))]), encoding="utf-8")
    g.write_text(line("m3", usage(100, 0, 0, 5)), encoding="utf-8")  # a subagent file
    assert analyze.transcript_tokens([f, g]) == usage(111, 22, 33, 49)
    assert analyze.transcript_tokens([tmp_path / "none.jsonl"]) is None


def test_raw_wins_over_transcript(tmp_path):
    sd = sd_of(tmp_path)
    wjson(sd / "logs" / "r.json", {"usage": usage(1, 2, 3, 4)})
    transcript(sd, "t/a", [line("m", usage(1, 2, 3, 4))])
    wjson(sd / "sessions" / "1-builder.json",
          session("builder", 1, "a", raw_log="logs/r.json", transcripts="t/a"))
    transcript(sd, "t/b", [line("m", usage(7, 8, 9, 10))])
    wjson(sd / "sessions" / "2-verifier.json", session("verifier", 1, "b", transcripts="t/b"))
    rows = {r["session_id"]: r for r in analyze.sessions_rows(tmp_path / "runs")}
    assert [rows["a"][c] for c in COLS] == [1, 2, 3, 4] and rows["a"]["tokens_source"] == "raw"
    assert [rows["b"][c] for c in COLS] == [7, 8, 9, 10]
    assert rows["b"]["tokens_source"] == "transcript"


def test_timed_out_or_interrupted_session_stays_empty(tmp_path):
    sd = sd_of(tmp_path)
    for n, (sid, kw) in enumerate([("t", dict(ok=False, cost_usd=None)),
                                   ("i", dict(interrupted=True))], start=1):
        transcript(sd, f"t/{sid}", [line("m", usage(7, 8, 9, 10))])
        wjson(sd / "sessions" / f"{n}-verifier.json",
              session("verifier", 1, sid, transcripts=f"t/{sid}", **kw))
    rows = analyze.sessions_rows(tmp_path / "runs")
    assert all(r[c] is None for r in rows for c in COLS)
    assert all(r["tokens_source"] == "" for r in rows)


def test_mismatch_disables_transcript_source(tmp_path, capsys):
    sd = sd_of(tmp_path)
    wjson(sd / "logs" / "r.json", {"usage": usage(1, 2, 3, 4)})
    transcript(sd, "t/a", [line("m", usage(1, 2, 3, 5))])  # disagrees with raw
    wjson(sd / "sessions" / "1-builder.json",
          session("builder", 1, "a", raw_log="logs/r.json", transcripts="t/a"))
    transcript(sd, "t/b", [line("m", usage(7, 8, 9, 10))])
    wjson(sd / "sessions" / "2-verifier.json", session("verifier", 1, "b", transcripts="t/b"))
    rows = {r["session_id"]: r for r in analyze.sessions_rows(tmp_path / "runs")}
    assert [rows["b"][c] for c in COLS] == [None] * 4 and rows["b"]["tokens_source"] == ""
    assert rows["a"]["tokens_source"] == "raw"
    assert "transcript tokens NOT used" in capsys.readouterr().err
    assert analyze.tokens_check(tmp_path / "runs") == 1
    assert "1 mismatch" in capsys.readouterr().out


def test_tokens_check_clean(tmp_path, capsys):
    sd = sd_of(tmp_path)
    wjson(sd / "logs" / "r.json", {"usage": usage(1, 2, 3, 4)})
    transcript(sd, "t/a", [line("m", usage(1, 2, 3, 4)), line("m", usage(1, 2, 3, 4))])
    wjson(sd / "sessions" / "1-builder.json",
          session("builder", 1, "a", raw_log="logs/r.json", transcripts="t/a"))
    assert analyze.tokens_check(tmp_path / "runs") == 0
    assert "1 sessions have both" in capsys.readouterr().out


def test_report_mentions_transcript_count(tmp_path):
    rows = [r + (",1,1,1,1,transcript" if r.split(",")[3] == "verifier" else ",1,1,1,1,raw")
            for r in _sessions() if r.split(",")[7]]
    repo = make_repo(tmp_path, **{"sessions.csv": rows})
    p = repo / "data" / "sessions.csv"
    head = TOKEN_HEAD + ",tokens_source"
    p.write_text(p.read_text(encoding="utf-8").replace(
        "audited,secret_redacted", "audited,secret_redacted,input_tokens,cache_creation_input_tokens,"
        "cache_read_input_tokens,output_tokens,tokens_source", 1), encoding="utf-8")
    cost = _section(report.render(repo), "What adopting costs")
    assert "4 sessions from the archived transcript" in cost
    assert "8 sessions from the agent's raw result log" in cost
