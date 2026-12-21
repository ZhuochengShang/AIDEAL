"""Offline tests for the matched RDPro regeneration follow-up."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from studies.followups import rdpro


def fake_result(passed=False):
    return dict(passed=passed, checked=True, code="candidate",
                status="pass" if passed else "compile", public_feedback="")


class RDProFollowupTests(unittest.TestCase):
    def test_selection_does_not_depend_on_final_pass(self):
        good, bad = fake_result(True), fake_result()
        self.assertFalse(rdpro.eligible([good]))
        for attempts in ([bad, good], [bad, bad, good], [bad, bad, bad]):
            self.assertTrue(rdpro.eligible(attempts))

    def test_missing_and_excess_attempts_stop(self):
        good, bad = fake_result(True), fake_result()
        for attempts in ([], [bad], [dict(bad, checked=False), good],
                         [bad, dict(good, checked=False)], [bad, bad],
                         [bad, good, good], [bad, bad, bad, good]):
            with self.assertRaises(ValueError):
                rdpro.eligible(attempts)

    def test_oracle_and_api_reach_are_both_required(self):
        verified = dict(status="checked", stage="pass", execution_pass=True,
                        oracle_pass=True, target_reached=True, public_feedback="")
        self.assertTrue(rdpro.verdict(verified)["passed"])
        for flag, stage in [("oracle_pass", "output"), ("target_reached", "api")]:
            mismatch = dict(verified, **{flag: False})
            with self.assertRaises(ValueError):
                rdpro.verdict(mismatch)
            self.assertFalse(rdpro.verdict(dict(mismatch, stage=stage))["passed"])
        with self.assertRaises(ValueError):
            rdpro.verdict(dict(verified, status="infrastructure"))

    def test_checker_pins_fail_before_execution(self):
        with TemporaryDirectory() as tmp, patch.object(rdpro.subprocess, "run") as run:
            wrapper = Path(tmp) / rdpro.REPLICATION / "scala_body.py"
            wrapper.parent.mkdir()
            wrapper.write_text("changed")
            with self.assertRaisesRegex(ValueError, "Changed wrapper"):
                rdpro.check(tmp, "case", "candidate", tmp)
            run.assert_not_called()

    def test_replay_receipt_includes_all_repairs_and_rejects_drift(self):
        rows = [dict(task=f"case{i}", initial=fake_result(),
                     repairs=[fake_result(True)] if i == 0 else [fake_result(), fake_result()])
                for i in range(13)]
        def check(_study, task, _code, folder):
            return fake_result(task == "case0" and folder.name == "round_01")

        with TemporaryDirectory() as tmp, patch.object(rdpro, "cohort", return_value=rows), \
                patch.object(rdpro, "check", side_effect=check), patch("builtins.print"):
            result = rdpro.revalidate(tmp, tmp)
            self.assertEqual(result["provider_calls"], 0)
            self.assertEqual(len(result["controls"]), 38)
            self.assertEqual(result["cohort"], rdpro.digest(rows))
            self.assertEqual(result, json.loads((Path(tmp)/"verified.json").read_text()))
            with self.assertRaisesRegex(ValueError, "already verified"):
                rdpro.revalidate(tmp, tmp)
            with patch.object(rdpro, "check", return_value=fake_result()):
                dest = Path(tmp)/"new"
                with self.assertRaisesRegex(ValueError, "Verdict changed"):
                    rdpro.revalidate(tmp, dest)
                self.assertFalse((dest / "verified.json").exists())


if __name__ == "__main__":
    unittest.main()
