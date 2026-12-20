"""The error catalogue exports bounded diagnostics and never runs the saved code."""
import json

import pytest

from scripts import collect_attempt_logs as reader


PATH = f"study/arm/apis/{'a'*20}/round_01/execution/run_python_demo--{'a'*64}/attempt_0001"


def sample(tmp_path):
    folder = tmp_path / PATH
    folder.mkdir(parents=True)
    (folder / "execution.json").write_text('{"exit_code":1}')
    (folder / "api_test.py").write_text("unrelated\nassert actual == expected\n")
    (folder / "response.txt").write_text("private response")
    (folder / "request.json").write_text("private request")
    (folder / "stdout.txt").write_text("private output")
    (folder / "stderr.txt").write_text(
        'private log\n  File "api_test.py", line 1\n  File "api_test.py", line 2\nAssertionError\n')
    return folder


def test_check_without_message_and_private_data(tmp_path):
    sample(tmp_path)
    result = reader.collect(tmp_path.resolve(), (PATH, False))
    assert result["diagnostic"] == "AssertionError"
    assert result["statement"] == "assert actual == expected"
    assert (result["source"], result["line"], result["exit"]) == ("api_test.py", 2, 1)
    assert "private" not in json.dumps(result)
    assert set(result["sha256"]) == {"execution.json", "api_test.py", "stderr.txt"}


@pytest.mark.parametrize("path", ["/"+PATH, "../"+PATH, PATH+"/request.json",
                                   PATH.replace('a'*20, 'b'*20, 1)])
def test_reject_unexpected_paths(path):
    with pytest.raises(ValueError):
        reader.validate(path)


def test_no_read_through_link(tmp_path):
    folder = sample(tmp_path)
    (folder / "stderr.txt").unlink()
    (folder / "stderr.txt").symlink_to(folder / "request.json")
    with pytest.raises(OSError):
        reader.collect(tmp_path.resolve(), (PATH, False))


def test_sanitize_exception_and_omit_noncheck_source(tmp_path):
    folder = sample(tmp_path)
    (folder / "stderr.txt").write_text(
        '  File "api_test.py", line 1\nValueError: /home/owner/doc /tmp/f x@example.org\n')
    result = reader.collect(tmp_path.resolve(), (PATH, False))
    assert result["diagnostic"] == "ValueError: <home>/doc <tmp>/f [email]"
    assert not result["statement"]
    (folder / "stderr.txt").write_text("ValueError: password=should_not_export\n")
    result = reader.collect(tmp_path.resolve(), (PATH, False))
    assert not result["diagnostic"] and "sensitive line omitted" in result["flags"]


def test_jvm_throw_site_and_first_compiler_error():
    trace = "at GeoJob.run(ApiTest.scala:372)\nat Main.main(ApiTest.scala:384)"
    assert reader.locate("ApiTest.scala", trace, "") == 372
    errors = "prefix/ApiTest.java:21: error: unknown\nApiTest.java:22: error: other"
    assert reader.locate("ApiTest.java", errors, "") == 21
    assert reader.excerpt(errors) == "ApiTest.java:21: error: unknown"


def test_cleanup_failure_does_not_replace_primary_error():
    diagnostic = "java.lang.AssertionError: wrong tile count"
    stream = "__RUN_ERR__ " + diagnostic + "\njava.io.IOException: Failed to delete"
    assert reader.excerpt(stream) == diagnostic


def test_incomplete_generation_has_no_execution(tmp_path):
    (tmp_path / PATH).mkdir(parents=True)
    result = reader.collect(tmp_path.resolve(), (PATH, True))
    assert result["exit"] is None and result["flags"] == ["not executed"]
    assert not any([result["statement"], result["diagnostic"], result["sha256"]])


def test_rejection_exports_recorded_input_error_without_inventing_an_exit_code(tmp_path):
    folder = sample(tmp_path)
    (folder / "execution.json").write_text(json.dumps(
        {"launched": False, "exit_code": None, "input_contract_error": "Keep gro_path."}))
    (folder / "stderr.txt").write_text("")
    result = reader.collect(tmp_path.resolve(), (PATH, False))
    assert result["exit"] is None
    assert result["diagnostic"] == "Keep gro_path."
    assert "rejected before execution" in result["flags"]
