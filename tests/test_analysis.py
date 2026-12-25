import json
import shutil
import threading
from types import SimpleNamespace

import pytest

from FauxPID.utils import resource_staging
from FauxPID.utils.dicom_analysis import analyze_all


@pytest.fixture
def small_output(tmp_path, profile_images):
    """An output folder whose Images/ holds two DICOMs in two subfolders."""
    for folder, file_name in (("Flatness", "flatness_perfect_10x10.dcm"), ("Symmetry", "symmetry_perfect_10x10.dcm")):
        (tmp_path / "Images" / folder).mkdir(parents=True)
        shutil.copy(profile_images / folder / file_name, tmp_path / "Images" / folder / file_name)
    return tmp_path


def relative_files(root):
    """Paths under root with forward slashes on every system."""
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


def test_analyze_all_mirrors_folder_structure(small_output):
    """analyze_all should write one result per DICOM under Analysis/, mirroring the subfolders under Images/."""
    messages = []
    analyze_all(output_dir=small_output, status_callback=messages.append)

    assert relative_files(small_output / "Analysis") == [
        "Flatness/flatness_perfect_10x10.txt",
        "Symmetry/symmetry_perfect_10x10.txt",
    ]
    assert messages[0].startswith("Found 2 DICOM file(s)")
    assert messages[-1].startswith("Analysis complete")


def test_analyze_all_output_formats(small_output):
    """output_format='json' should write valid JSON files; the default should write pformat text with a .txt suffix."""
    analyze_all(output_dir=small_output, output_format="json", status_callback=lambda message: None)
    result = json.loads((small_output / "Analysis" / "Flatness" / "flatness_perfect_10x10.json").read_text(encoding="utf-8"))
    assert result["x_metrics"]["Flatness Calculation by Variance (%)"] == 0.0

    analyze_all(output_dir=small_output, status_callback=lambda message: None)
    text = (small_output / "Analysis" / "Flatness" / "flatness_perfect_10x10.txt").read_text(encoding="utf-8")
    assert text.startswith("{") and "'x_metrics'" in text
    with pytest.raises(json.JSONDecodeError):
        json.loads(text)


def test_analyze_all_reports_failures(small_output):
    """A DICOM that fails to analyze should be counted in the final 'done with N error(s)' status and get a result file containing the error."""
    (small_output / "Images" / "Flatness" / "broken.dcm").write_text("this is not a DICOM file")
    messages = []
    failures = analyze_all(output_dir=small_output, output_format="json", status_callback=messages.append)

    assert failures == 1
    assert messages[-1] == "Analysis done with 1 error(s)."
    assert any(message.startswith("Failed on") and "broken.dcm" in message for message in messages)
    broken = json.loads((small_output / "Analysis" / "Flatness" / "broken.json").read_text(encoding="utf-8"))
    assert list(broken) == ["error"]
    # The good files are still analyzed.
    good = json.loads((small_output / "Analysis" / "Flatness" / "flatness_perfect_10x10.json").read_text(encoding="utf-8"))
    assert "x_metrics" in good


def test_analyze_all_continues_when_a_result_cannot_be_written(small_output):
    """If neither the result nor the error can be written, the file should count as a failure and the rest still be analyzed."""
    (small_output / "Analysis" / "Flatness" / "flatness_perfect_10x10.json").mkdir(parents=True)  # a folder is in the way
    messages = []
    failures = analyze_all(output_dir=small_output, output_format="json", status_callback=messages.append)

    assert failures == 1
    assert any(message.startswith("Could not write") for message in messages)
    assert (small_output / "Analysis" / "Symmetry" / "symmetry_perfect_10x10.json").is_file()


def test_analyze_all_with_no_dicoms(tmp_path):
    """analyze_all should report that no .dcm files were found and write nothing when Images/ is empty."""
    (tmp_path / "Images").mkdir()
    messages = []
    analyze_all(output_dir=tmp_path, status_callback=messages.append)

    assert len(messages) == 1 and messages[0].startswith("No .dcm files found")
    assert not (tmp_path / "Analysis").exists()


def test_run_analysis_respects_options(tmp_path):
    """analysis_gui.run_analysis should only generate the selected image types and only analyze when 'Run analysis on generated images' is selected."""
    pytest.importorskip("tkinter")  # analysis_gui imports tkinter; no display is needed for run_analysis itself
    from FauxPID.app.analysis_gui import run_analysis

    output = tmp_path / "DICOM_GENERATION_OUTPUT"

    run_analysis(tmp_path, ["Penumbra"], [], lambda message: None)
    assert [p.name for p in (output / "Images").iterdir()] == ["Penumbra"]
    assert len(list((output / "Images" / "Penumbra").glob("*.dcm"))) == 5
    assert not list(output.rglob("*.png"))
    assert not (output / "Analysis").exists()

    run_analysis(
        tmp_path,
        ["Penumbra"],
        ["Run analysis on generated images", "Include PNG with each DICOM", "Results as JSON (default is .txt)"],
        lambda message: None,
    )
    assert len(list((output / "Images" / "Penumbra").glob("*.png"))) == 5
    assert len(list((output / "Analysis" / "Penumbra").glob("*.json"))) == 5


def test_run_analysis_stages_resources(tmp_path, monkeypatch):
    """run_analysis should copy the shared resources and each selected image type's resources into Resources/."""
    pytest.importorskip("tkinter")
    from FauxPID.app.analysis_gui import run_analysis

    resources = tmp_path / "resources"
    (resources / "Penumbra").mkdir(parents=True)
    (resources / "Flatness").mkdir()
    (resources / "shared.txt").write_text("shared")
    (resources / "Penumbra" / "penumbra_notes.txt").write_text("penumbra")
    (resources / "Flatness" / "flatness_notes.txt").write_text("flatness")
    monkeypatch.setattr(resource_staging, "RESOURCES_DIR", resources)

    run_analysis(tmp_path / "out", ["Penumbra"], [], lambda message: None)

    staged = tmp_path / "out" / "DICOM_GENERATION_OUTPUT" / "Resources"
    assert relative_files(staged) == ["Penumbra/penumbra_notes.txt", "shared.txt"]


@pytest.mark.parametrize("outcome, status, succeeded", [
    (0, "✔  Done!", True),
    (2, "✖  Images generated, but 2 could not be analyzed. See the Analysis folder.", True),
    (ValueError("bad folder"), "✖  Error: ValueError('bad folder')", False),
])
def test_gui_shows_how_the_run_ended(monkeypatch, outcome, status, succeeded):
    """The last status should say if images could not be analyzed or run_analysis raised, not "Done!". No window is opened."""
    pytest.importorskip("tkinter")
    from FauxPID.app import analysis_gui

    def fake_run_analysis(**kwargs):
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(analysis_gui, "run_analysis", fake_run_analysis)
    finished = threading.Event()
    statuses, callbacks = [], []

    def after(delay, callback):
        """Keeps status changes until the worker is done, as tkinter also runs them later."""
        if callback == finished.set:
            callback()
        else:
            callbacks.append(callback)

    # Stands in for the window.
    window = SimpleNamespace(
        folder_var=SimpleNamespace(get=lambda: "somewhere"), image_type_vars={}, other_vars={},
        run_btn=SimpleNamespace(configure=lambda **kwargs: None), progress=SimpleNamespace(start=lambda interval: None),
        _save_settings=lambda: None, _set_status=lambda message, error=False: statuses.append((message, error)),
        _on_done=finished.set, after=after,
    )
    analysis_gui.AnalysisGUI._on_run(window)
    assert finished.wait(timeout=10)
    for callback in callbacks:
        callback()

    assert statuses[-1] == (status, outcome != 0)
    assert window._run_succeeded is succeeded
