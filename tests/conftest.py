"""
Shared fixtures. The generated images are made once per test session and reused, since
generating and analyzing them is the slow part of the suite.
"""
import pytest

from FauxPID.algorithms.metrics import run_analysis_on_path
from FauxPID.images.create_image import ImageGenerator

PROFILE_FAMILIES = ("artifacts", "cax_offset", "field_size", "flatness", "symmetry", "penumbra")


def generate_profile_images(images_dir, include_png=False):
    """Generates every image family except Winston-Lutz into images_dir."""
    generator = ImageGenerator(images_dir, include_png=include_png)
    for family in PROFILE_FAMILIES:
        getattr(generator, f"generate_{family}_images")()
    return images_dir


@pytest.fixture(scope="session")
def profile_images(tmp_path_factory):
    """Images/ folder holding every image family except Winston-Lutz, generated without PNGs."""
    return generate_profile_images(tmp_path_factory.mktemp("profiles") / "Images")


@pytest.fixture(scope="session")
def profile_results(profile_images):
    """Returns a function giving the analysis results for an image, e.g. results("Flatness", "flatness_perfect_10x10.dcm")."""
    cache = {}

    def results(folder, file_name):
        key = (folder, file_name)
        if key not in cache:
            cache[key] = run_analysis_on_path(profile_images / folder / file_name)
        return cache[key]

    return results


@pytest.fixture(scope="session")
def winston_lutz_images(tmp_path_factory):
    """Images/Winston-Lutz folder holding every scenario, generated without PNGs."""
    images_dir = tmp_path_factory.mktemp("winston_lutz") / "Images"
    ImageGenerator(images_dir, include_png=False).generate_winston_lutz_images()
    return images_dir / "Winston-Lutz"


@pytest.fixture(scope="session")
def winston_lutz_analyses(winston_lutz_images):
    """Returns a function giving pylinac's analyzed WinstonLutz object for a scenario folder."""
    from pylinac import WinstonLutz

    cache = {}

    def analysis(folder):
        if folder not in cache:
            wl = WinstonLutz(winston_lutz_images / folder)
            wl.analyze(bb_size_mm=6)
            cache[folder] = wl
        return cache[folder]

    return analysis
