"""
dicom_analysis.py

Walks DICOM_GENERATION_OUTPUT/Images/ recursively, runs your pylinac-based
analyzer on every .dcm file found, and writes results to a mirrored path
under DICOM_GENERATION_OUTPUT/Analysis/.

Folder structure:
    DICOM_GENERATION_OUTPUT/
      Images/
        Flatness/
          scan_001.dcm
        Field Size/
          scan_001.dcm
      Analysis/
        Flatness/
          scan_001.txt
        Field Size/
          scan_001.txt

Usage (called from run_analysis in analysis_gui.py):
    from dicom_analysis import analyze_all

    analyze_all(output_dir=output_dir, status_callback=status_callback)
"""
import json
from pathlib import Path
from pprint import pformat
from ..algorithms.metrics import run_analysis_on_path  # ← replace with your import


_IMAGES_DIR      = "Images"
_ANALYSIS_DIR    = "Analysis"


def _write_result(output_path: Path, result: dict, fmt: str) -> None:
    text = json.dumps(result, indent=4) if fmt == "json" else pformat(result)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(text, encoding="utf-8")


def analyze_all(
    output_dir: str | Path,
    output_format: str = "txt",
    status_callback: callable = print,
) -> int:
    """
    Find every .dcm file under output_dir/Images/ and write
    the analysis result string to the mirrored path under
    output_dir/Analysis/, replacing the .dcm extension with .txt.

    Args:
        output_dir:      Top-level directory chosen by the user in the GUI.
        status_callback: Callable that accepts a string — updates the GUI status bar.

    Returns the number of files that could not be analyzed or whose result could not be written.
    """
    base         = Path(output_dir)
    images_root  = base / _IMAGES_DIR
    analysis_root = base / _ANALYSIS_DIR

    fmt = output_format.lower().strip()

    dcm_files = sorted(images_root.rglob("*.dcm"))
    if not dcm_files:
        status_callback(f"No .dcm files found under {images_root}")
        return 0

    status_callback(f"Found {len(dcm_files)} DICOM file(s) — starting analysis…")

    errors = []
    for i, dcm_path in enumerate(dcm_files, start=1):
        # Preserve the subfolder structure (e.g. Flatness/scan_001.dcm)
        relative    = dcm_path.relative_to(images_root)
        output_path = (analysis_root / relative).with_suffix(f".{fmt}")

        status_callback(f"[{i}/{len(dcm_files)}] {relative}")

        try:
            _write_result(output_path, run_analysis_on_path(dcm_path), fmt)
        except Exception as exc:
            msg = f"Failed on {relative}: {exc}"
            status_callback(msg)
            errors.append(msg)
            # Still write a result file so the failure is visible next to the other results.
            try:
                _write_result(output_path, {"error": f"Error analyzing {dcm_path}: {exc}"}, fmt)
            except OSError as write_exc:
                status_callback(f"Could not write {output_path}: {write_exc}")

    if errors:
        status_callback(f"Analysis done with {len(errors)} error(s).")
    else:
        status_callback(f"Analysis complete -> {analysis_root}")
    return len(errors)
