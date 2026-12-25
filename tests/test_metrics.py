from types import SimpleNamespace

import numpy as np
from pylinac.core.image_generator import AS1200Image
import pylinac.core.image_generator.layers as layers
import pytest
from FauxPID.algorithms import metrics
from FauxPID.algorithms.metrics import run_analysis_on_path
from FauxPID.images import profiles

def test_perfect_image(tmp_path):
    simulator_instance = AS1200Image()
    simulator_instance.add_layer(
        layers.PerfectFieldLayer(field_size_mm=(100, 100))
    )
    file_out_name = tmp_path / "test_perfect_image.dcm"

    simulator_instance.generate_dicom(file_out_name=file_out_name)
    results = run_analysis_on_path(file_out_name)

    assert results["x_metrics"]["Flatness Calculation by Variance (%)"] == 0.0
    assert results["x_metrics"]["Flatness Calculation by Ratio (IEC) (%)"] == 100.0
    assert results["x_metrics"]["Flatness Calculation by CAX Variance"] == 0.0
    assert results["x_metrics"]["Flatness Calculation by CAX Ratio"] == 1.0
    assert results["x_metrics"]["Symmetry Calculation by CAX Point Difference (%)"] == 0.0
    assert results["x_metrics"]["Symmetry Calculation by Point Ratio (IEC 976) (%)"] == 100.0
    assert results["x_metrics"]["Symmetry Calculation by Area (%)"] == 0.0
    assert abs(results["x_metrics"]["Field Size Calculation by FWHM (mm)"] - 100.0) < 1e-1
    assert abs(results["x_metrics"]["CAX Offset from Beam Center (mm)"]) < 1e-3

    assert results["y_metrics"]["Flatness Calculation by Variance (%)"] == 0.0
    assert results["y_metrics"]["Flatness Calculation by Ratio (IEC) (%)"] == 100.0
    assert results["y_metrics"]["Flatness Calculation by CAX Variance"] == 0.0
    assert results["y_metrics"]["Flatness Calculation by CAX Ratio"] == 1.0
    assert results["y_metrics"]["Symmetry Calculation by CAX Point Difference (%)"] == 0.0
    assert results["y_metrics"]["Symmetry Calculation by Point Ratio (IEC 976) (%)"] == 100.0
    assert results["y_metrics"]["Symmetry Calculation by Area (%)"] == 0.0
    assert abs(results["y_metrics"]["Field Size Calculation by FWHM (mm)"] - 100.0) < 1e-1
    assert abs(results["y_metrics"]["CAX Offset from Beam Center (mm)"]) < 1e-3

NOT_IMPLEMENTED = pytest.mark.skip(reason="not yet implemented")

# One detector pixel of the default AS1200 imager at the default SID, in mm at isocentre.
# Edges are found to the nearest pixel, so a measured width or position can be out by about this much.
PIXEL_MM = 0.336

FIELD_SIZE = "Field Size Calculation by FWHM (mm)"
CAX_OFFSET = "CAX Offset from Beam Center (mm)"
FLATNESS_VARIANCE = "Flatness Calculation by Variance (%)"
FLATNESS_IEC_RATIO = "Flatness Calculation by Ratio (IEC) (%)"
FLATNESS_CAX_RATIO = "Flatness Calculation by CAX Ratio"
SYMMETRY_POINT_DIFFERENCE = "Symmetry Calculation by CAX Point Difference (%)"
SYMMETRY_POINT_RATIO = "Symmetry Calculation by Point Ratio (IEC 976) (%)"
SYMMETRY_AREA = "Symmetry Calculation by Area (%)"


# --- Helper functions ---

def test_get_transition_indices_raises_when_threshold_not_crossed():
    """get_transition_indices should raise ValueError for a profile that never exceeds the threshold."""
    with pytest.raises(ValueError):
        metrics.get_transition_indices(np.array([0.0, 1.0, 2.0, 1.0, 0.0]), threshold=2.0)
    assert metrics.get_transition_indices(np.array([0.0, 1.0, 2.0, 1.0, 0.0]), threshold=0.5) == (1, 3)


def test_get_field_indices_uses_whole_profile_max_when_cax_outside_field():
    """For a field offset so far that the CAX is outside it, the 50% level should come from the profile max, not the CAX value."""
    # Background of 1 with a field of 10 at indices 7-9; the CAX (index 5) is in the background.
    # Half of the CAX value (0.5) would select the whole profile; half of the maximum (5) selects the field.
    values = np.array([1, 1, 1, 1, 1, 1, 1, 10, 10, 10, 1], dtype=float)
    assert metrics.get_field_indices(values) == (7, 9)


def test_get_cax_value_odd_and_even_lengths():
    """get_cax_value should return the middle value for odd-length profiles and the mean of the two middle values for even lengths."""
    assert metrics.get_cax_value(np.array([1.0, 2.0, 7.0, 4.0, 5.0])) == 7.0
    assert metrics.get_cax_value(np.array([1.0, 2.0, 4.0, 5.0])) == 3.0


# --- Known-answer tests: each generated image should measure as designed ---

@pytest.mark.parametrize("file_name, designed_mm", [
    ("field_size_perfect_10x10.dcm", 100),
    ("field_size_realistic_10x10.dcm", 100),
    ("field_size_realistic_20x20.dcm", 200),
])
def test_field_size_realistic_images(profile_results, file_name, designed_mm):
    """The unrotated field size images should measure their designed size by FWHM in both axes, to within a pixel."""
    results = profile_results("Field Size", file_name)
    assert results["x_metrics"][FIELD_SIZE] == pytest.approx(designed_mm, abs=PIXEL_MM)
    assert results["y_metrics"][FIELD_SIZE] == pytest.approx(designed_mm, abs=PIXEL_MM)


@pytest.mark.parametrize("extra_mm", [10, 5, 1])
def test_field_size_plus_images(profile_results, extra_mm):
    """
    field_size_plus_{10,5,1}_mm images are 10, 5 and 1 mm larger along x than the 10x10 the metadata reports.
    They are rotated 5 degrees, which by itself adds to the measured width, so they are compared with
    field_size_rotated_5_degrees_10x10, the same field without the extra size. Each edge is found to the
    nearest pixel, so the difference of two widths can be out by two pixels.
    """
    rotated = profile_results("Field Size", "field_size_rotated_5_degrees_10x10.dcm")
    enlarged = profile_results("Field Size", f"field_size_plus_{extra_mm}_mm_10x10.dcm")

    growth_x = enlarged["x_metrics"][FIELD_SIZE] - rotated["x_metrics"][FIELD_SIZE]
    growth_y = enlarged["y_metrics"][FIELD_SIZE] - rotated["y_metrics"][FIELD_SIZE]
    assert growth_x == pytest.approx(extra_mm, abs=2 * PIXEL_MM)
    assert growth_y == pytest.approx(0, abs=2 * PIXEL_MM)

    # The extra size is added on one side only, so the beam centre moves by half of it.
    assert enlarged["x_metrics"][CAX_OFFSET] == pytest.approx(extra_mm / 2, abs=2 * PIXEL_MM)


# The (down, right) offset in mm that each file name gives. Written out here, not read from profiles.CAX_OFFSETS,
# so that a wrong value in that table fails the test. A name without an axis means x.
DESIGNED_CAX_OFFSETS = {
    "cax_offset_10_mm_10x10.dcm": (0, 10),
    "cax_offset_5_mm_10x10.dcm": (0, 5),
    "cax_offset_1_mm_10x10.dcm": (0, 1),
    "cax_offset_minus_3_mm_x_10x10.dcm": (0, -3),
    "cax_offset_minus_1_mm_y_10x10.dcm": (-1, 0),
    "cax_offset_5_mm_y_10x10.dcm": (5, 0),
    "cax_offset_7_mm_x_and_y_10x10.dcm": (7, 7),
}


def test_every_cax_offset_image_has_a_designed_offset():
    assert set(DESIGNED_CAX_OFFSETS) == set(profiles.CAX_OFFSETS)


@pytest.mark.parametrize("file_name, offset_mm", list(DESIGNED_CAX_OFFSETS.items()))
def test_cax_offset_images(profile_results, file_name, offset_mm):
    """
    Each CAX offset image should report its designed offset. The table above gives (down, right) in mm,
    as pylinac's cax_offset_mm does, so the first value is the y metric and the second the x metric.
    Positive means the beam centre is to the right of, or below, the CAX.
    """
    results = profile_results("CAX Offset", file_name)
    assert results["x_metrics"][CAX_OFFSET] == pytest.approx(offset_mm[1], abs=PIXEL_MM / 2)
    assert results["y_metrics"][CAX_OFFSET] == pytest.approx(offset_mm[0], abs=PIXEL_MM / 2)
    # Moving the field should not change its size.
    assert results["x_metrics"][FIELD_SIZE] == pytest.approx(100, abs=PIXEL_MM)
    assert results["y_metrics"][FIELD_SIZE] == pytest.approx(100, abs=PIXEL_MM)


@pytest.mark.parametrize("file_name, metric, designed", [
    ("flatness_two_percent_variance_10x10.dcm", FLATNESS_VARIANCE, 2.0),
    ("flatness_two_percent_IEC_ratio_10x10.dcm", FLATNESS_IEC_RATIO, 102.0),
    ("flatness_two_percent_CAX_ratio_10x10.dcm", FLATNESS_CAX_RATIO, 1.02),
])
def test_flatness_two_percent_images(profile_results, file_name, metric, designed):
    """flatness_two_percent_variance, _IEC_ratio and _CAX_ratio should give 2% on their matching metric (2.0, 102.0 and 1.02 respectively)."""
    results = profile_results("Flatness", file_name)
    tolerance = 0.0001 if metric == FLATNESS_CAX_RATIO else 0.01
    assert results["x_metrics"][metric] == pytest.approx(designed, abs=tolerance)
    assert results["y_metrics"][metric] == pytest.approx(designed, abs=tolerance)


def test_flatness_images_are_ordered_by_horn_height(profile_results):
    """Whatever their exact values, a perfect field should be flatter than a filtered one, and that flatter than one with excess horns."""
    perfect = profile_results("Flatness", "flatness_perfect_10x10.dcm")["x_metrics"]
    filtered = profile_results("Flatness", "flatness_filtered_10x10.dcm")["x_metrics"]
    excess = profile_results("Flatness", "flatness_excess_horns_10x10.dcm")["x_metrics"]
    for metric in (FLATNESS_VARIANCE, FLATNESS_IEC_RATIO, FLATNESS_CAX_RATIO):
        assert perfect[metric] < filtered[metric] < excess[metric], metric
    assert perfect[FLATNESS_VARIANCE] == 0.0
    assert perfect[FLATNESS_IEC_RATIO] == 100.0
    assert perfect[FLATNESS_CAX_RATIO] == 1.0


@pytest.mark.parametrize("file_name, metric, designed, tolerance", [
    ("symmetry_two_percent_x_cax_point_difference_10x10.dcm", SYMMETRY_POINT_DIFFERENCE, 2.0, 0.01),
    ("symmetry_two_percent_x_point_ratio_10x10.dcm", SYMMETRY_POINT_RATIO, 102.0, 0.01),
    ("symmetry_two_percent_x_area_10x10.dcm", SYMMETRY_AREA, 2.0, 0.01),
])
def test_symmetry_two_percent_images(profile_results, file_name, metric, designed, tolerance):
    """symmetry_two_percent_x_{cax_point_difference,point_ratio,area} should give 2% on their matching metric in x and none in y."""
    results = profile_results("Symmetry", file_name)
    assert results["x_metrics"][metric] == pytest.approx(designed, abs=tolerance)
    assert results["y_metrics"][SYMMETRY_POINT_DIFFERENCE] == pytest.approx(0, abs=tolerance)
    assert results["y_metrics"][SYMMETRY_POINT_RATIO] == pytest.approx(100, abs=tolerance)
    assert results["y_metrics"][SYMMETRY_AREA] == pytest.approx(0, abs=tolerance)


def test_symmetry_sign_conventions(profile_results):
    """
    symmetry_positive_y and symmetry_negative_y should give opposite signs, matching the metric docstrings:
    point difference is negative, and area positive, when the right (lower) side is higher.
    """
    positive = profile_results("Symmetry", "symmetry_positive_y_10x10.dcm")
    negative = profile_results("Symmetry", "symmetry_negative_y_10x10.dcm")

    assert positive["y_metrics"][SYMMETRY_POINT_DIFFERENCE] < 0 < negative["y_metrics"][SYMMETRY_POINT_DIFFERENCE]
    assert negative["y_metrics"][SYMMETRY_AREA] < 0 < positive["y_metrics"][SYMMETRY_AREA]
    # The point ratio is the larger side over the smaller, so it is above 100 either way.
    assert positive["y_metrics"][SYMMETRY_POINT_RATIO] > 100
    assert negative["y_metrics"][SYMMETRY_POINT_RATIO] > 100
    # The slope is along y only.
    for results in (positive, negative):
        assert results["x_metrics"][SYMMETRY_POINT_DIFFERENCE] == pytest.approx(0, abs=0.01)
        assert results["x_metrics"][SYMMETRY_AREA] == pytest.approx(0, abs=0.01)


# --- The IEC metrics' region of interest (docs/ALGORITHMS.md, "The IEC region") ---

def metric_with_dip(metric_class, left_mm, right_mm, distance_mm):
    """
    The metric of a flat field reaching left_mm and right_mm from the CAX, with a dip at distance_mm on the right. 
    It is above 100 only if the dip is inside the region of interest. 
    """
    dpmm = 10
    middle = 3000
    position = (np.arange(2 * middle + 1) - middle) / dpmm
    values = np.where((position >= -left_mm) & (position <= right_mm), 1.0, 0.0)
    values[np.abs(position - distance_mm) < 0.15] = 0.9
    metric = metric_class()
    metric.profile = SimpleNamespace(values=values, cax_index=middle, dpmm=dpmm)
    return metric.calculate()


@pytest.mark.parametrize("metric_class", [metrics.FlatnessCalculationByRatio, metrics.SymmetryCalculationByPointRatio])
@pytest.mark.parametrize("field_cm, region_cm", [(5, 3), (8, 6), (10, 8), (15, 12), (20, 16), (30, 24), (35, 29), (40, 34)])
def test_iec_region_width_by_field_size(metric_class, field_cm, region_cm):
    """The region is the field less 2 cm up to 10 cm, 80% of it up to 30 cm, and less 6 cm above. The size is the whole field's, not half of it."""
    half_field, half_region = field_cm * 5, region_cm * 5
    assert metric_with_dip(metric_class, half_field, half_field, half_region - 0.5) > 100
    assert metric_with_dip(metric_class, half_field, half_field, half_region + 0.5) == 100


def test_iec_region_of_an_off_center_field():
    """A field reaching 40 mm left and 60 mm right of the CAX is a 10 cm field, so the flatness region reaches 50 mm to the right."""
    assert metric_with_dip(metrics.FlatnessCalculationByRatio, 40, 60, 49.5) > 100
    assert metric_with_dip(metrics.FlatnessCalculationByRatio, 40, 60, 50.5) == 100


@pytest.mark.parametrize("left_mm, right_mm, region_right_mm", [(70, 130, 110), (130, 70, 50), (150, 200, 170), (200, 150, 120)])
def test_iec_region_has_equal_margins(left_mm, right_mm, region_right_mm):
    """An off-center field gives up the same length at each edge: 20 mm of a 20 cm field and 30 mm of a 35 cm field."""
    assert metric_with_dip(metrics.FlatnessCalculationByRatio, left_mm, right_mm, region_right_mm - 0.5) > 100
    assert metric_with_dip(metrics.FlatnessCalculationByRatio, left_mm, right_mm, region_right_mm + 0.5) == 100


# --- Error handling ---

def test_run_analysis_on_path_raises_for_invalid_file(tmp_path):
    """run_analysis_on_path should raise (not return an error dict) when the file is not a readable DICOM image."""
    not_dicom = tmp_path / "not_a_dicom.dcm"
    not_dicom.write_text("this is not a DICOM file")
    with pytest.raises(Exception):
        run_analysis_on_path(not_dicom)


@pytest.mark.parametrize("metric_class", [
    metrics.FlatnessCalculationByVariance,
    metrics.FlatnessCalculationByRatio,
    metrics.FlatnessCalculationByCaxVariance,
    metrics.FlatnessCalculationByCaxRatio,
    metrics.SymmetryCalculationByCAXPointDifference,
])
def test_metrics_raise_when_cax_outside_field(metric_class):
    """Metrics that need the CAX inside the field should raise ValueError when it is not."""
    metric = metric_class()
    # A field at indices 7-9 of a 10-point profile, with the CAX at 4.5.
    metric.profile = SimpleNamespace(values=np.array([0, 0, 0, 0, 0, 0, 0, 1, 1, 1], dtype=float), cax_index=4.5, dpmm=1)
    with pytest.raises(ValueError, match="CAX index is not between"):
        metric.calculate()


# --- Open question: profile centering (see docs/DEVELOPERS.md) ---

@NOT_IMPLEMENTED
def test_cax_index_matches_array_midpoint_for_offset_fields():
    """
    For the CAX Offset images, compare pylinac's profile.cax_index with the array midpoint used by get_cax_value()
    under Centering.BEAM_CENTER and Centering.NONE, and pin down which centering mode gives the designed offsets.
    """
