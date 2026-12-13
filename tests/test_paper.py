"""The paper's numbers still follow from the saved results."""

import pytest

from experiments import label_shift_intervals, paper_numbers
from experiments.common import output_dir, read_csv
from experiments.settle_predictions import failure_criteria, settle


def test_every_printed_number_matches_the_saved_results(capsys):
    paper_numbers.main([])
    assert "numbers match" in capsys.readouterr().out


def test_the_verdicts_on_the_predictions():
    assert {k: v for k, (v, _) in settle().items()} == dict(
        P1="held", P2="failed", P3="held", P4="failed", P5="failed", P6="held",
        P7="held in part")


def test_no_failure_criterion_fired():
    assert not [c for c in failure_criteria() if c[-1]]


def test_the_interval_check_regenerates_saved_fits(tmp_path):
    label_shift_intervals.main(["--out", str(tmp_path), "--fits", "2"])
    new = read_csv(str(tmp_path / "label_shift_intervals.csv"))
    saved = [r for r in read_csv("out/label_shift_intervals.csv")
             if int(r["rep"]) < 2]
    assert new == saved


def test_the_saved_results_cannot_be_overwritten():
    with pytest.raises(SystemExit, match="saved results"):
        output_dir(paper_numbers.HERE + "/out")
