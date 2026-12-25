import numpy as np
from matplotlib import pyplot as plt
import math

from pylinac import FieldProfileAnalysis, Centering, Normalization, Edge
from pylinac.metrics.profile import (
    ProfileMetric,
)

# Finds the value of the central axis (CAX) by taking the average of the two middle values in the profile. This is a common method for finding the CAX value in a profile, as it is less sensitive to noise than taking the maximum value.
def get_cax_value(values: np.ndarray) -> float:
    length = len(values)
    return (values[length // 2] + values[(length - 1) // 2]) / 2

def get_transition_indices(values: np.ndarray, threshold: float) -> tuple[int, int]:
    """
    Finds the indices of the left and right transitions in the profile, where the values cross a specified threshold. 
    The left transition is found by iterating from the beginning of the profile until a value greater than the threshold is found, and vice versa. 
    If the threshold is not crossed in the profile, a ValueError is raised.
    This is a slow operation and can be optimized in the future. 
    """
    length = len(values)

    left_transition = -1
    for i in range(length):
        if values[i] > threshold:
            left_transition = i
            break

    right_transition = -1
    for i in range(length - 1, -1, -1):
        if values[i] > threshold:
            right_transition = i
            break
    
    if left_transition == -1 or right_transition == -1:
        raise ValueError("Threshold not crossed in the profile.")
    
    return left_transition, right_transition


def get_field_indices(values: np.ndarray, fwxm_ratio: float = 0.5) -> tuple[int, int]:
    """
    Finds the indices of the left and right field edges in the profile default calculating using Full Width Half Max (FWHM). 
    If the CAX is not between the left and right field edges, then the half max value is calculated using the max value over the whole profile. 
    Where the edges of a region are in between indices, the indices closer to the beam center are used.
    """
    max_value = np.max(values)
    fwxm_max = max_value * fwxm_ratio
    left_index, right_index = get_transition_indices(values, fwxm_max)
    cax_index = (len(values) - 1) / 2
    if left_index < cax_index and right_index > cax_index:
        cax_value = get_cax_value(values)
        fifty_percent_cax = cax_value * fwxm_ratio
        left_index, right_index = get_transition_indices(values, fifty_percent_cax)

    return left_index, right_index

def iec_side_length_mm(field_size_mm: float, side_length_mm: float) -> float:
    """
    How far the IEC metrics' region of interest reaches on one side of the center, in mm, for a side of the field that 
    is side_length_mm long. See docs/ALGORITHMS.md, "The IEC region". 
    The size of the whole field decides the reduction, and each side gives up half of it, whatever its own length. 
    """
    if field_size_mm <= 100:
        return side_length_mm - 10
    if field_size_mm <= 300:
        return side_length_mm - 0.1 * field_size_mm
    return side_length_mm - 30

class FieldsizeCalculationByFWHM(ProfileMetric):
    """
    This metric calculates the field size of a profile by finding the full width at half maximum (FWHM) of the profile. 
    The FWHM is calculated by finding the indices of the left and right transitions in the profile, where the values cross half of the maximum value. 
    The field size is then calculated by taking the difference between the right and left transition indices and multiplying by the distance per pixel in mm. 
    Where the edges of a region are in between indices, the indices closer to the center are used.
    """
    name = "Field Size Calculation by FWHM"
    unit = "mm"

    def __init__(self, color="g", linestyle="-."):
        super().__init__(color=color, linestyle=linestyle)

    def calculate(self) -> float:
        left_index, right_index = get_field_indices(self.profile.values)
        return (right_index - left_index + 1) / self.profile.dpmm

class CAXOffsetFromBeamCenter(ProfileMetric):
    """
    This metric calculates the CAX offset from the beam center by finding the indices of the left and right field edges in 
    the profile using FWHM, and then calculating the distance from the beam center to the CAX in mm. 
    The beam center is calculated as the midpoint between the left and right field edges calculated by FWHM. 
    Positive values indicate the beam center is to the right of, or below (outward), the CAX. 
    Where the edges of a region are in between indices, the indices closer to the center are used.
    """
    name = "CAX Offset from Beam Center"
    unit = "mm"

    def __init__(self, color="g", linestyle="-."):
        super().__init__(color=color, linestyle=linestyle)

    def calculate(self) -> float:
        left_index, right_index = get_field_indices(self.profile.values)
        beam_center_index = (left_index + right_index) / 2
        cax_index = self.profile.cax_index
        return (beam_center_index - cax_index) / self.profile.dpmm

### FLATNESS METRICS ###
class FlatnessCalculationByVariance(ProfileMetric):
    """
    This metric calculates the flatness of a profile by taking 
    80% of the field region calculated using Full Width Half Max (FWHM) and finding (max-min)/(max+min). 
    This assumes each pixel in the profile corresponds to a consistent length in mm, 
    which may not always be the case.
    Where the edges of a region are in between indices, the indices closer to the center are used. 
    """
    name = "Flatness Calculation by Variance"
    unit = "%"

    def __init__(self, in_field_ratio: float = 0.8, color="g", linestyle="-."):
        super().__init__(color=color, linestyle=linestyle)
        self.in_field_ratio = in_field_ratio

    def calculate(self) -> float:
        values = self.profile.values
        cax_index = self.profile.cax_index
        left_field_index, right_field_index = get_field_indices(values)
        if left_field_index > cax_index or right_field_index < cax_index:
            raise ValueError("CAX index is not between the left and right field indices.")

        left_roi_index = math.ceil(cax_index - (cax_index - left_field_index) * self.in_field_ratio) # Round towards center
        right_roi_index = math.floor(cax_index + (right_field_index - cax_index) * self.in_field_ratio) # Round towards center
        if values[left_roi_index:right_roi_index+1].max() + values[left_roi_index:right_roi_index+1].min() == 0:
            raise ValueError("Cannot calculate flatness variance.")
        return (
            100
            * (values[left_roi_index:right_roi_index+1].max() - values[left_roi_index:right_roi_index+1].min())
            / (values[left_roi_index:right_roi_index+1].max() + values[left_roi_index:right_roi_index+1].min())
        )

class FlatnessCalculationByRatio(ProfileMetric):
    """
    This metric calculates the flatness ratio of a profile, by the method known as the IEC one. The standard itself was not consulted; 
    see docs/ALGORITHMS.md. 
    The region of interest (ROI) is dependent on the field size, which is determined by FWHM. 
    The ratio is then the max/min within the ROI. 
    Where the edges of a region are in between indices, the indices closer to the center are used.
    """
    name = "Flatness Calculation by Ratio (IEC)"
    unit = "%"

    def __init__(self, color="g", linestyle="-."):
        super().__init__(color=color, linestyle=linestyle)

    def calculate(self) -> float:
        
        values = self.profile.values
        cax_index = self.profile.cax_index
        left_field_index, right_field_index = get_field_indices(values)
        if left_field_index > cax_index or right_field_index < cax_index:
            raise ValueError("CAX index is not between the left and right field indices.")

        left_length_mm = (cax_index - left_field_index) / self.profile.dpmm
        right_length_mm = (right_field_index - cax_index) / self.profile.dpmm

        field_size_mm = left_length_mm + right_length_mm

        left_roi_index = math.ceil(cax_index - iec_side_length_mm(field_size_mm, left_length_mm) * self.profile.dpmm)  # Round towards center
        right_roi_index = math.floor(cax_index + iec_side_length_mm(field_size_mm, right_length_mm) * self.profile.dpmm)  # Round towards center

        if values[left_roi_index:right_roi_index+1].min() == 0:
            raise ValueError("Minimum value in the ROI is zero, cannot calculate flatness ratio.")
        return (
            100
            * (values[left_roi_index:right_roi_index+1].max())
            / (values[left_roi_index:right_roi_index+1].min())
        )

class FlatnessCalculationByCaxVariance(ProfileMetric):
    """
    This metric calculates the flatness of a profile by finding 
    (max-min)/CAX value within the field found by FWHM. 
    Where the edges of a region are in between indices, the indices closer to the center are used.
    """
    name = "Flatness Calculation by CAX Variance"
    unit = ""

    def __init__(self, color="g", linestyle="-."):
        super().__init__(color=color, linestyle=linestyle)

    def calculate(self) -> float:
        
        values = self.profile.values
        cax_value = get_cax_value(values)
        cax_index = self.profile.cax_index
        left_field_index, right_field_index = get_field_indices(values)
        if left_field_index > cax_index or right_field_index < cax_index:
            raise ValueError("CAX index is not between the left and right field indices.")

        left_roi_index = left_field_index
        right_roi_index = right_field_index
        return (
            (values[left_roi_index:right_roi_index+1].max()
            - values[left_roi_index:right_roi_index+1].min())
            / cax_value
        )

class FlatnessCalculationByCaxRatio(ProfileMetric):
    """
    This metric calculates the flatness of a profile by finding 
    max/CAX value within 90% of the field found by FWHM. 
    Where the edges of a region are in between indices, the indices closer to the center are used.
    """
    name = "Flatness Calculation by CAX Ratio"
    unit = ""

    def __init__(self, color="g", linestyle="-."):
        super().__init__(color=color, linestyle=linestyle)

    def calculate(self) -> float:
        values = self.profile.values
        cax_value = get_cax_value(values)
        cax_index = self.profile.cax_index
        left_field_index, right_field_index = get_field_indices(values, )
        if left_field_index > cax_index or right_field_index < cax_index:
            raise ValueError("CAX index is not between the left and right field indices.")

        left_roi_index = math.ceil(cax_index - (cax_index - left_field_index) * 0.9)  # Round towards center
        right_roi_index = math.floor(cax_index + (right_field_index - cax_index) * 0.9)  # Round towards center
        return (
            (values[left_roi_index:right_roi_index+1].max())
            / cax_value
        )
    
### SYMMETRY METRICS ###
class SymmetryCalculationByCAXPointDifference(ProfileMetric):
    """
    This metric calculates the symmetry of a profile by finding 
    the maximum difference between symmetric points with respect to the CAX. 
    Negative values indicate the right side is higher and positive values indicate the left side is higher.
    Where the edges of a region are in between indices, the indices closer to the center are used.
    """
    name = "Symmetry Calculation by CAX Point Difference"
    unit = "%"

    def __init__(self, color="g", linestyle="-."):
        super().__init__(color=color, linestyle=linestyle)

    def calculate(self) -> float:
        values = self.profile.values
        cax_value = get_cax_value(values)
        cax_index = self.profile.cax_index
        left_field_index, right_field_index = get_field_indices(values)
        if left_field_index > cax_index or right_field_index < cax_index:
            raise ValueError("CAX index is not between the left and right field indices.")

        left_roi_index = math.ceil(cax_index - (cax_index - left_field_index) * 0.8)  # Round towards center
        right_roi_index = math.floor(cax_index + (right_field_index - cax_index) * 0.8)  # Round towards center

        left_index = math.floor(cax_index)
        right_index = math.ceil(cax_index)

        max_difference = 0
        while left_index >= left_roi_index and right_index <= right_roi_index:
            difference = (values[left_index] - values[right_index])
            if abs(difference) > abs(max_difference):
                max_difference = difference
            left_index -= 1
            right_index += 1
        return max_difference / cax_value * 100
        
class SymmetryCalculationByPointRatio(ProfileMetric):
    """
    This metric calculates the symmetry point ratio of a profile, by the method known as the IEC one. The standard itself was not 
    consulted; see docs/ALGORITHMS.md. 
    The field size is determined using FWHM and the ROI from the length of the field. 
    The ratio is calculated by finding the maximum ratio between symmetric points with respect to the beam centre. 
    This assumes each pixel in the profile corresponds to a consistent length in mm, which may not always be the case.
    Where the edges of a region are in between indices, the indices closer to the center are used.
    """
    name = "Symmetry Calculation by Point Ratio (IEC 976)"
    unit = "%"

    def __init__(self, color="g", linestyle="-."):
        super().__init__(color=color, linestyle=linestyle)

    def calculate(self) -> float:
        values = self.profile.values
        left_field_index, right_field_index = get_field_indices(values)
        beam_centre_index = (left_field_index + right_field_index) / 2

        left_length_mm = (beam_centre_index - left_field_index) / self.profile.dpmm
        right_length_mm = (right_field_index - beam_centre_index) / self.profile.dpmm

        field_size_mm = left_length_mm + right_length_mm

        left_roi_index = math.ceil(beam_centre_index - iec_side_length_mm(field_size_mm, left_length_mm) * self.profile.dpmm)  # Round towards center
        right_roi_index = math.floor(beam_centre_index + iec_side_length_mm(field_size_mm, right_length_mm) * self.profile.dpmm)  # Round towards center

        left_index = math.floor(beam_centre_index)
        right_index = math.ceil(beam_centre_index)

        max_difference = 0
        max_right_value = 1
        max_left_value = 1
        while left_index >= left_roi_index and right_index <= right_roi_index:
            difference = values[right_index] - values[left_index]
            if abs(difference) > abs(max_difference):
                max_difference = difference
                max_right_value = values[right_index]
                max_left_value = values[left_index]
            left_index -= 1
            right_index += 1

        if max_difference > 0:
            return max_right_value / max_left_value * 100
        else:
            return max_left_value / max_right_value * 100
        
    
class SymmetryCalculationByLocalPointDifference(ProfileMetric):
    name = "Symmetry Calculation by Local Point Difference"
    unit = ""

    def __init__(self, color="g", linestyle="-."):
        super().__init__(color=color, linestyle=linestyle)

    def calculate(self) -> float:
        raise NotImplementedError("This metric does not make sense for computer generated EPIDs and is not implemented.")
    
class SymmetryCalculationByArea(ProfileMetric):
    """
    This metric calculates the symmetry of a profile by finding the area under the curve on either side of the beam center within a specified region of interest (ROI) and finding the difference divided by the sum. 
    The area is approximated using trapezoidal integration. If the value is negative, it indicates the left side is higher. 
    Where the edges of a region are in between indices, the indices closer to the center are used.
    """
    name = "Symmetry Calculation by Area"
    unit = "%"

    def __init__(self, in_field_ratio: float = 0.8, color="g", linestyle="-."):
        super().__init__(color=color, linestyle=linestyle)
        self.in_field_ratio = in_field_ratio

    def calculate(self) -> float:
        values = self.profile.values
        left_field_index, right_field_index = get_field_indices(values)
        beam_centre_index = (left_field_index + right_field_index) / 2

        left_roi_index = math.ceil(beam_centre_index - (beam_centre_index - left_field_index) * self.in_field_ratio)  # Round towards center
        right_roi_index = math.floor(beam_centre_index + (right_field_index - beam_centre_index) * self.in_field_ratio)  # Round towards center

        left_index = math.floor(beam_centre_index)
        right_index = math.ceil(beam_centre_index)

        left_area_sum = 0
        right_area_sum = 0
        while left_index >= left_roi_index and right_index <= right_roi_index :
            left_area_sum += values[left_index] + (values[left_index - 1] - values[left_index]) / 2 
            right_area_sum += values[right_index] + (values[right_index + 1] - values[right_index]) / 2
            left_index -= 1
            right_index += 1
        return (right_area_sum - left_area_sum) / (right_area_sum + left_area_sum) * 200

def run_analysis_on_path(dcm_path) -> dict:
    """
    Takes in a path to a DICOM file and runs analysis on the field profiles using the custom metrics defined above. 
    Returns a dictionary of the results with alias (human readable) names for the metrics.
    Raises any exception from loading or analyzing the image so callers can report the failure.
    """
    analysis = FieldProfileAnalysis(str(dcm_path))
    analysis.analyze(
        # TODO: needs exploration (see docs/DEVELOPERS.md, "Open question: profile centering").
        # Centering.NONE may be more appropriate, and the metrics mix profile.cax_index with
        # get_cax_value() (array midpoint), which may disagree for offset fields.
        centering=Centering.BEAM_CENTER,
        #centering=Centering.GEOMETRIC_CENTER,
        normalization=Normalization.NONE,
        edge_type=Edge.FWHM,
        ground=True,
        metrics=(
            FieldsizeCalculationByFWHM(),
            CAXOffsetFromBeamCenter(),

            FlatnessCalculationByVariance(),
            FlatnessCalculationByRatio(), 
            FlatnessCalculationByCaxVariance(),
            FlatnessCalculationByCaxRatio(), 

            SymmetryCalculationByCAXPointDifference(),
            SymmetryCalculationByPointRatio(),
            SymmetryCalculationByArea(),
        ),
    )
    return analysis.results_data(
        as_dict=True, 
        by_alias=True, 
        exclude={
            "x_metrics": {"values"}, 
            "y_metrics": {"values"}, 
            "centering": True, 
            "pylinac_version": True, 
            "normalization": True, 
            "edge_type": True, 
            "ground": True,
            "center": True, 
        }
    )

