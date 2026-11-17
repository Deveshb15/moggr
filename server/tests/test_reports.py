import asyncio

from moggr import mcp_tools, reports
from moggr.events import Hub


def report(root, job, name, when, response):
    d = root / job
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{when}.md").write_text(f"# Cron Job: {name}\n\n**Job ID:** {job}\n**Run Time:** {when}\n\n"
                                  f"## Prompt\n\nsecret instructions\n\n## Response\n\n{response}\n")


def corpus(tmp_path):
    root = tmp_path / "output"
    report(root, "k1", "research: split keyboards India", "2026-11-13_08-16",
           "Best wireless split: Parix Corne MX at ₹10,999.")
    report(root, "h1", "research: free static hosting", "2026-11-12_10-00",
           "Cloudflare Pages has no published bandwidth cap. Vercel caps at 100 GB.")
    report(root, "r1", "Stretch reminder", "2026-11-14_09-00", "Time to stretch, keyboard warrior.")
    return root


def test_the_matching_report_comes_back_with_its_topic_date_and_text_but_never_the_prompt(tmp_path):
    out = reports.search(corpus(tmp_path), "which split keyboard")
    top = out["matches"][0]
    assert top["topic"] == "split keyboards India" and top["date"] == "2026-11-13_08-16"
    assert "Parix Corne MX" in top["text"] and "secret instructions" not in top["text"]


def test_same_day_reports_sort_by_time(tmp_path):
    report(tmp_path, "a", "research: morning", "2026-11-13 08:00:00", "x")
    report(tmp_path, "b", "research: evening", "2026-11-13 20:00:00", "x")
    assert [r["topic"] for r in reports.load(tmp_path)] == ["evening", "morning"]


def test_reminders_and_other_jobs_are_never_searchable(tmp_path):
    root = corpus(tmp_path)
    assert all(r["topic"] != "Stretch reminder" for r in reports.load(root))
    assert [m["topic"] for m in reports.search(root, "stretch warrior")["matches"]] == []


def test_any_query_word_can_match_not_all_of_them(tmp_path):
    out = reports.search(corpus(tmp_path), "free website host no bandwidth cap")
    assert out["matches"][0]["topic"] == "free static hosting"


def test_a_question_spanning_two_reports_returns_both(tmp_path):
    out = reports.search(corpus(tmp_path), "keyboards and bandwidth")
    assert {m["topic"] for m in out["matches"]} == {"split keyboards India", "free static hosting"}


def test_no_match_lists_every_report_topic_newest_first(tmp_path):
    out = reports.search(corpus(tmp_path), "electric scooters")
    assert out["matches"] == []
    assert [r["topic"] for r in out["all_reports"]] == ["split keyboards India", "free static hosting"]


def test_missing_folder_or_malformed_files_give_empty_results(tmp_path):
    assert reports.search(tmp_path / "nope", "anything") == {"matches": [], "all_reports": []}
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "a.md").write_text("# Cron Job: research: broken\nno response section")
    assert reports.load(tmp_path) == []


def test_long_reports_are_capped(tmp_path):
    report(tmp_path, "l1", "research: long one", "2026-11-01", "monitor " * 5000)
    assert len(reports.search(tmp_path, "monitor")["matches"][0]["text"]) == reports.CAP


def call(tools, name, args):
    return asyncio.run(tools.call_tool(name, args))


def test_search_reports_tool_answers_from_the_files_or_says_it_isnt_set_up(tmp_path):
    assert "search isn" in str(call(mcp_tools.build(None, None, Hub()), "search_reports", {"query": "x"}))
    tools = mcp_tools.build(None, None, Hub(), reports=corpus(tmp_path))
    assert "Parix Corne MX" in str(call(tools, "search_reports", {"query": "split keyboard"}))


def test_task_reports_are_searchable_like_research(tmp_path):
    report(tmp_path, "t1", "task: GitHub account", "2026-11-17_08-00", "Created the GitHub account zoro-bot.")
    got = reports.search(tmp_path, "github")["matches"]
    assert [m["topic"] for m in got] == ["GitHub account"]


def test_latest_reads_the_newest_run_of_one_job(tmp_path):
    report(tmp_path, "t1", "task: x", "2026-11-17_08-00", "old run")
    report(tmp_path, "t1", "task: x", "2026-11-17_09-00", "new run")
    assert reports.latest(tmp_path, "t1") == "new run"
    assert reports.latest(tmp_path, "nope") == "" and reports.latest(tmp_path, "../t1") == ""


def test_summary_is_one_plain_sentence():
    s = reports.summary
    assert s("Found 3 keyboards. The K2 wins.\n\nMore") == "Found 3 keyboards."
    assert s("# Report\n\n**Created** the [account](https://github.com/x) zoro-bot!") == "Created the account zoro-bot!"
    assert s("- Needs you: approve the Google sign-in. Reply on Telegram.") == "Needs you: approve the Google sign-in."
    long = s("word " * 100)
    assert len(long) <= 161 and long.endswith("…")
    assert s("") == "" and s("---\n| a | b |") == ""
    assert s("3 keyboards under ₹5,000 fit. More.") == "3 keyboards under ₹5,000 fit."
    assert s("1. Two picks stand out.") == "Two picks stand out." and s("> - quoted item.") == "quoted item."
