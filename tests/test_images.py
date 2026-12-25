from pathlib import Path

import numpy as np
import pydicom
import pytest

from FauxPID.images import artifacts, profiles, winston_lutz
from FauxPID.images.create_image import ImageGenerator

# One detector pixel of the default AS1200 imager at the default SID, in mm, and the largest value it can record.
PIXEL_MM = 0.336
FULL_SCALE = 65535

NOT_IMPLEMENTED = pytest.mark.skip(reason="not yet implemented")

EXPECTED_PROFILE_FILES = {
    "Artifacts": {name for name, *_ in artifacts.PATCH_ARTIFACTS} | {"artifact_zero_4_columns_10x10.dcm"},
    "CAX Offset": set(profiles.CAX_OFFSETS),
    "Field Size": {
        "field_size_perfect_10x10.dcm",
        "field_size_realistic_10x10.dcm",
        "field_size_realistic_20x20.dcm",
        "field_size_rotated_5_degrees_10x10.dcm",
        "field_size_plus_10_mm_10x10.dcm",
        "field_size_plus_5_mm_10x10.dcm",
        "field_size_plus_1_mm_10x10.dcm",
    },
    "Flatness": set(profiles.FLATNESS_HORNS) | {"flatness_perfect_10x10.dcm", "flatness_imperfect_fff_10x10.dcm"},
    "Symmetry": set(profiles.SYMMETRY_SLOPES) | {"symmetry_perfect_10x10.dcm"},
    "Penumbra": set(profiles.PENUMBRA_BLUR),
}

AXIS_TAGS = {"gantry": "GantryAngle", "coll": "BeamLimitingDeviceAngle", "couch": "PatientSupportAngle"}


def winston_lutz_files(folder: Path):
    """Yields (path, axis, angle) for every image in a Winston-Lutz scenario folder."""
    for path in sorted(folder.glob("*.dcm")):
        axis, angle = path.stem.rsplit("_", 2)[-2:]
        yield path, axis, int(angle)


def jaw_positions(path):
    """Returns the (x, y) jaw positions recorded in a generated DICOM."""
    devices = pydicom.dcmread(path).ExposureSequence[0].BeamLimitingDeviceSequence
    return [float(v) for v in devices[0].LeafJawPositions], [float(v) for v in devices[1].LeafJawPositions]


def test_each_generator_writes_expected_files(profile_images, winston_lutz_images):
    """Each ImageGenerator.generate_*_images method should write exactly the expected DICOM file names into its folder."""
    assert {p.name for p in profile_images.iterdir()} == set(EXPECTED_PROFILE_FILES)
    for folder, expected in EXPECTED_PROFILE_FILES.items():
        assert {p.name for p in (profile_images / folder).iterdir()} == expected, folder

    assert {p.name for p in winston_lutz_images.iterdir()} == {s.folder for s in winston_lutz.SCENARIOS}
    for scenario in winston_lutz.SCENARIOS:
        expected = {
            f"{scenario.file_prefix}_{axis}_{angle:03d}.dcm"
            for axis in ("coll", "couch", "gantry")
            for angle in getattr(scenario, axis)
        }
        assert {p.name for p in (winston_lutz_images / scenario.folder).iterdir()} == expected, scenario.folder


def test_include_png_toggle(tmp_path, profile_images):
    """With include_png=True every DICOM should have a matching PNG; with include_png=False there should be none."""
    ImageGenerator(tmp_path, include_png=True).generate_penumbra_images()
    dicoms = sorted((tmp_path / "Penumbra").glob("*.dcm"))
    assert len(dicoms) == len(profiles.PENUMBRA_BLUR)
    for dicom_path in dicoms:
        assert dicom_path.with_suffix(".png").is_file()

    # The session's images are generated with include_png=False.
    assert not list(profile_images.rglob("*.png"))


def test_metadata_written(profile_images):
    """Generated DICOMs should carry the angles, jaw positions and identifying values written by add_metadata."""
    path = profile_images / "Flatness" / "flatness_perfect_10x10.dcm"
    ds = pydicom.dcmread(path)
    assert float(ds.GantryAngle) == 0.0
    assert float(ds.BeamLimitingDeviceAngle) == 0.0
    assert float(ds.PatientSupportAngle) == 0.0
    assert ds.StationName == "TDCreator"
    assert ds.Manufacturer == "TDCreator"
    assert [float(v) for v in ds.IsocenterPosition] == [0.0, 0.0, 0.0]
    assert jaw_positions(path) == ([-50.0, 50.0], [-50.0, 50.0])


def test_field_size_20x20_jaw_metadata(profile_images):
    """field_size_realistic_20x20 should record jaw positions of +/-100 mm; the other field size images +/-50 mm."""
    for path in sorted((profile_images / "Field Size").glob("*.dcm")):
        half_width = 100.0 if path.name == "field_size_realistic_20x20.dcm" else 50.0
        assert jaw_positions(path) == ([-half_width, half_width], [-half_width, half_width]), path.name


def test_artifact_dead_columns_are_zero(profile_images):
    """artifact_zero_4_columns should have exactly 4 zero-valued columns, 30% of the field width to the right of centre."""
    pixels = pydicom.dcmread(profile_images / "Artifacts" / "artifact_zero_4_columns_10x10.dcm").pixel_array
    dpmm = 1 / 0.336
    centre = pixels.shape[1] // 2
    # Look only inside the field: outside it every column is zero anyway.
    half_field = int(40 * dpmm)
    rows = slice(pixels.shape[0] // 2 - half_field, pixels.shape[0] // 2 + half_field)
    columns = np.arange(centre - half_field, centre + half_field)
    dead = [int(c) for c in columns if not pixels[rows, c].any()]

    first_dead = centre + int(artifacts.FIELD_SIZE_MM * dpmm * 30.0 / 100)
    assert dead == [first_dead, first_dead + 1, first_dead + 2, first_dead + 3]


# --- Pixel values of images that no metric checks ---

def pixel_values(path):
    return pydicom.dcmread(path).pixel_array.astype(float)


def central_profile(path, axis):
    """The positions in mm and values of the profile through the image center, along "x" or "y"."""
    pixels = pixel_values(path)
    if axis == "y":
        pixels = pixels.T
    rows, columns = pixels.shape
    values = pixels[rows // 2 - 1: rows // 2 + 1].mean(axis=0)
    return (np.arange(columns) - (columns - 1) / 2) * PIXEL_MM, values


@pytest.mark.parametrize("file_name, signal, height_mm, width_mm", [
    ("artifact_detector_decrease_10x10.dcm", -0.1, 5, 5),
    ("artifact_detector_increase_10x10.dcm", 0.1, 5, 5),
    ("artifact_vertical_bar_10x10.dcm", 0.5, 100, 5),
])
def test_patch_artifacts(profile_images, file_name, signal, height_mm, width_mm):
    """
    The patch should be the designed size and strength (as a part of full scale), 10 mm to the right of the CAX.
    The rest of the field is symmetrical, so the image minus its mirror image leaves the patch. Blur spreads the
    patch out but keeps its sum and its center, and adds its sigma squared (2 mm) to the variance, which is L^2/12 for a length L.
    """
    pixels = pixel_values(profile_images / "Artifacts" / file_name)
    rows, columns = pixels.shape
    patch = (pixels - pixels[:, ::-1])[:, columns // 2:] / FULL_SCALE
    x = (np.arange(columns // 2) + 0.5) * PIXEL_MM
    y = (np.arange(rows) - (rows - 1) / 2) * PIXEL_MM

    assert patch.sum() * PIXEL_MM ** 2 / (signal * height_mm) == pytest.approx(width_mm, abs=1)
    assert (patch.sum(axis=0) * x).sum() / patch.sum() == pytest.approx(10, abs=PIXEL_MM)
    assert (patch.sum(axis=1) * y).sum() / patch.sum() == pytest.approx(0, abs=PIXEL_MM)
    variance = (patch.sum(axis=1) * y ** 2).sum() / patch.sum()
    assert np.sqrt(12 * (variance - 2 ** 2)) == pytest.approx(height_mm, abs=1)


@pytest.mark.parametrize("axis", ["x", "y"])
@pytest.mark.parametrize("file_name, width_mm", [
    ("penumbra_perfect.dcm", 0),
    ("penumbra_1_mm.dcm", 1),
    ("penumbra_2_mm.dcm", 2),
    ("penumbra_realistic.dcm", 3.4),
    ("penumbra_10_mm.dcm", 10),
])
def test_penumbra_widths(profile_images, file_name, width_mm, axis):
    """
    The distance from 80% to 20% at both edges should be the one in the name or, for penumbra_realistic, in
    docs/IMAGEOPTIONS.md. The levels are relative to the unblurred field, whose horns make it uneven.
    """
    position, unblurred = central_profile(profile_images / "Penumbra" / "penumbra_perfect.dcm", axis)
    values = central_profile(profile_images / "Penumbra" / file_name, axis)[1]
    edge_value = unblurred[unblurred > 0][-1]
    for side in (-1, 1):
        outer = position * side > 30
        distance, level = abs(position[outer])[::side], values[outer][::side] / edge_value  # from 30 mm outward

        def distance_at(wanted):
            last = np.flatnonzero(level >= wanted)[-1]
            return np.interp(wanted, [level[last + 1], level[last]], [distance[last + 1], distance[last]])

        assert distance_at(0.2) - distance_at(0.8) == pytest.approx(width_mm, abs=max(PIXEL_MM, 0.05 * width_mm))


@pytest.mark.parametrize("axis", ["x", "y"])
def test_fff_profile_shape(profile_images, axis):
    """The FFF field should fall off from the CAX as pylinac's default FFF beam does: a Gaussian 40% high with a sigma of 80 mm."""
    position, values = central_profile(profile_images / "Flatness" / "flatness_imperfect_fff_10x10.dcm", axis)
    inside = abs(position) < 40
    expected = 1 - 0.4 * (1 - np.exp(-position[inside] ** 2 / (2 * 80 ** 2)))
    assert values[inside] / values[inside].max() == pytest.approx(expected, abs=0.001)


@pytest.mark.parametrize("file_name, slope_x, slope_y", [
    ("symmetry_x_and_y_gradient_10x10.dcm", 0.8, 0.8),
    ("symmetry_positive_y_10x10.dcm", 0, 0.8),
    ("symmetry_negative_y_10x10.dcm", 0, -0.6),
])
def test_symmetry_gradients(profile_images, file_name, slope_x, slope_y):
    """The signal 20 mm right of (or below) the CAX over that 20 mm left of (or above) it should follow the slope, which is per image width."""
    for axis, slope in (("x", slope_x), ("y", slope_y)):
        position, values = central_profile(profile_images / "Symmetry" / file_name, axis)
        low, high = np.interp([-20, 20], position, values)
        reach = 20 / (len(position) * PIXEL_MM)  # 20 mm as a part of the image width
        assert high / low == pytest.approx((1 + slope * (0.5 + reach)) / (1 + slope * (0.5 - reach)), abs=0.001), axis


@NOT_IMPLEMENTED
def test_artifact_vertical_bar_metadata(tmp_path):
    """artifact_vertical_bar is currently saved without add_metadata; decide whether that is intended and test the chosen behaviour."""


def test_winston_lutz_metadata_matches_file_name(winston_lutz_images):
    """Every Winston-Lutz file named *_{coll,couch,gantry}_NNN should record angle NNN on that axis and 0 on the others."""
    checked = 0
    for scenario in winston_lutz.SCENARIOS:
        for path, axis, angle in winston_lutz_files(winston_lutz_images / scenario.folder):
            ds = pydicom.dcmread(path, stop_before_pixels=True)
            for other_axis, tag in AXIS_TAGS.items():
                expected = angle if other_axis == axis else 0
                assert float(getattr(ds, tag)) == expected, (path.name, tag)
            checked += 1
    assert checked == sum(len(s.coll) + len(s.couch) + len(s.gantry) for s in winston_lutz.SCENARIOS)


@pytest.mark.parametrize("scenario", winston_lutz.SCENARIOS, ids=lambda s: s.folder)
def test_winston_lutz_bb_position(winston_lutz_analyses, scenario):
    """
    The BB that pylinac finds in each Winston-Lutz image should sit at the scenario's offset for that angle,
    whatever the collimator rotation. Scenario offsets are (down, right); pylinac reports the vector from the
    field centre to the BB as (x to the right, y down). These images include random noise, so the tolerance
    is a fraction of a pixel rather than zero.
    """
    analysis = winston_lutz_analyses(scenario.folder)
    assert len(analysis.images) == len(scenario.coll) + len(scenario.couch) + len(scenario.gantry)
    for image in analysis.images:
        axis, angle = Path(str(image.path)).stem.rsplit("_", 2)[-2:]
        down, right = getattr(scenario, axis)[int(angle)]
        assert float(image.cax2bb_vector.x) == pytest.approx(right, abs=0.1), (axis, angle)
        assert float(image.cax2bb_vector.y) == pytest.approx(down, abs=0.1), (axis, angle)


def test_winston_lutz_scenarios_analyze_with_pylinac(winston_lutz_analyses):
    """Each Winston-Lutz folder should load in pylinac's WinstonLutz analysis; 'perfect' should have the BB on the field centre in every image."""
    for scenario in winston_lutz.SCENARIOS:
        results = winston_lutz_analyses(scenario.folder).results_data()
        assert results.num_total_images == len(scenario.coll) + len(scenario.couch) + len(scenario.gantry), scenario.folder

    perfect = winston_lutz_analyses("perfect").results_data()
    assert perfect.max_2d_cax_to_bb_mm == pytest.approx(0, abs=0.1)

    # A BB 1 mm from isocentre should never appear more than 1 mm from the field centre.
    for folder in ("1mm_right", "1mm_out"):
        assert winston_lutz_analyses(folder).results_data().max_2d_cax_to_bb_mm == pytest.approx(1, abs=0.1), folder


def projection_disagreements(bb_position_mm):
    """
    Compares WinstonLutzScenario.from_bb_position with pylinac's own forward projection (IEC 61217) for a BB at
    (x right, y in, z up), at every gantry and couch angle. Returns the angles where they differ by more than 0.05 mm.
    pylinac takes the left/right position as "left", and returns (right, towards the gantry) at the isocentre plane.
    """
    from pylinac.winston_lutz import bb_projection_with_rotation

    x, y, z = bb_position_mm
    scenario = winston_lutz.WinstonLutzScenario.from_bb_position("comparison", "", bb_position_mm)
    disagreements = []
    for axis, angles in (("gantry", winston_lutz.GANTRY_ANGLES), ("couch", winston_lutz.COUCH_ANGLES)):
        for angle in angles:
            rotation = {"gantry": angle, "couch": 0} if axis == "gantry" else {"gantry": 0, "couch": angle}
            right, towards_gantry = bb_projection_with_rotation(offset_left=-x, offset_up=z, offset_in=y, **rotation)
            down, scenario_right = getattr(scenario, axis)[angle]
            if abs(right - scenario_right) > 0.05 or abs(-towards_gantry - down) > 0.05:
                disagreements.append((axis, angle))
    return disagreements


@pytest.mark.parametrize("bb_position_mm", [(1, 0, 0), (0, 1, 0), (0, 0, 1), (2, 3, 0), (2, 3, 6)])
def test_projection_matches_pylinac(bb_position_mm):
    """The projected offsets should match pylinac's IEC 61217 model at every gantry and couch angle, for a BB displaced along any axis."""
    assert projection_disagreements(bb_position_mm) == []


def test_complex_scenario_is_read_by_pylinac_as_designed(winston_lutz_analyses):
    """pylinac should report the shift that brings the 'complex (2, 3, 6)' BB back to isocentre: the opposite of its position."""
    shift = winston_lutz_analyses("complex (2, 3, 6)").bb_shift_vector
    assert (shift.x, shift.y, shift.z) == pytest.approx((-2, -3, -6), abs=0.1)


def test_generation_is_deterministic_without_noise(tmp_path, profile_images):
    """The profile images have no random noise layer, so generating them twice should give identical pixel data."""
    generator = ImageGenerator(tmp_path, include_png=False)
    generator.generate_cax_offset_images()
    generator.generate_symmetry_images()
    for folder in ("CAX Offset", "Symmetry"):
        for second in sorted((tmp_path / folder).glob("*.dcm")):
            first = profile_images / folder / second.name
            assert np.array_equal(pydicom.dcmread(first).pixel_array, pydicom.dcmread(second).pixel_array), second.name


def test_from_bb_position_reproduces_fixed_position_scenarios():
    """from_bb_position should give the same offsets as the hand-written tables for scenarios with a fixed BB."""
    from FauxPID.images.winston_lutz import SCENARIOS, WinstonLutzScenario

    positions = {
        "perfect": (0, 0, 0),
        "1mm_right": (1, 0, 0),
        "1mm_out": (0, -1, 0),
        "complex (2, 3, 6)": (2, 3, 6),
        "outlier": (2, 3, 6),
    }
    # The outlier image is deliberately off: 5 mm further down the image than the geometry gives.
    deliberate_exceptions = {("outlier", "gantry", 315): (2, 5.657)}
    for scenario in SCENARIOS:
        if scenario.folder not in positions:
            continue
        computed = WinstonLutzScenario.from_bb_position(scenario.folder, "", positions[scenario.folder])
        for axis in ("coll", "couch", "gantry"):
            expected = dict(getattr(computed, axis))
            for (folder, exception_axis, angle), offset in deliberate_exceptions.items():
                if folder == scenario.folder and exception_axis == axis:
                    expected[angle] = offset
            assert getattr(scenario, axis) == pytest.approx(expected), (scenario.folder, axis)


def test_sample_scenario_is_documented_and_not_generated():
    """SAMPLE_SCENARIO is a template: 1.5 mm in projects 1.5 mm up the image, and it is not in SCENARIOS."""
    from FauxPID.images.winston_lutz import SAMPLE_SCENARIO, SCENARIOS

    assert SAMPLE_SCENARIO not in SCENARIOS
    assert SAMPLE_SCENARIO.folder == "1.5mm_in"
    assert SAMPLE_SCENARIO.coll[0] == (-1.5, 0.0)
    assert SAMPLE_SCENARIO.gantry[90] == (-1.5, 0.0)
    assert SAMPLE_SCENARIO.couch[90] == (0.0, -1.5)


def test_every_scenario_has_a_description():
    """Every Winston-Lutz scenario should say in plain language what it simulates."""
    from FauxPID.images.winston_lutz import SCENARIOS

    for scenario in SCENARIOS:
        assert scenario.description.strip(), scenario.folder


def test_dicom_software_version_matches_pyproject():
    """Generated DICOMs are stamped with PROJECT_VERSION, which should be the version in pyproject.toml, not the "0.0.0" fallback."""
    import tomllib
    from pathlib import Path
    from FauxPID.utils.dicom_metadata import PROJECT_VERSION

    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    with pyproject.open("rb") as f:
        assert PROJECT_VERSION == tomllib.load(f)["project"]["version"]


def test_software_version_of_an_installed_package(tmp_path, monkeypatch):
    """Without a pyproject.toml, as when installed from a wheel, the version should come from the package metadata, and "0.0.0" is the last resort."""
    from FauxPID.utils import dicom_metadata

    monkeypatch.setattr(dicom_metadata, "__file__", str(tmp_path / "FauxPID" / "utils" / "dicom_metadata.py"))
    monkeypatch.setattr(dicom_metadata.metadata, "version", lambda name: "9.8.7")
    assert dicom_metadata._load_software_version() == "9.8.7"

    def not_installed(name):
        raise dicom_metadata.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(dicom_metadata.metadata, "version", not_installed)
    assert dicom_metadata._load_software_version() == "0.0.0"
