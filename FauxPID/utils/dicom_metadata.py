from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
import tomllib

import pydicom as dicom

#TODO: The PyInstaller EXE bundles neither pyproject.toml nor the package metadata, so it reports "0.0.0". Consider a static constant
def _load_software_version() -> str:
    """
    Gets the software version from the pyproject.toml file or, when FauxPID is installed as a package and has no such file, 
    from the package metadata. If neither gives a version, returns "0.0.0".
    """
    pyproject_path = Path(__file__).resolve().parents[2] / "pyproject.toml"  # repository root
    try:
        with pyproject_path.open("rb") as pyproject_file:
            project_data = tomllib.load(pyproject_file)
        return project_data["project"]["version"]
    except (FileNotFoundError, KeyError, tomllib.TOMLDecodeError):
        pass
    try:
        return metadata.version("FauxPID")
    except metadata.PackageNotFoundError:
        return "0.0.0"


PROJECT_VERSION = _load_software_version()


def add_metadata(
        file_name, 
        gantry_angle=0.0, 
        beam_limiting_device_angle=0.0,
        patient_support_angle=0.0,
        leaf_jaw_x_positions=[-50.0, 50.0], 
        leaf_jaw_y_positions=[-50.0, 50.0]
    ):
    """
    Adds metadata to the DICOM file specified by file_name. 
    """
    ds = dicom.dcmread(file_name)
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    
    ds.InstanceCreationDate = datetime.now().strftime('%Y%m%d')
    ds.InstanceCreationTime = datetime.now().strftime('%H%M%S')
    ds.AcquisitionDate = datetime.now().strftime('%Y%m%d')
    ds.AcquisitionTime = datetime.now().strftime('%H%M%S')

    ds.StationName = 'TDCreator'
    ds.Manufacturer = 'TDCreator'
    ds.OperatorsName = 'TDCreator'

    ds.PatientBirthDate = epoch.strftime('%Y%m%d')
    ds.PatientBirthTime = epoch.strftime('%H%M%S')

    ds.SoftwareVersions = PROJECT_VERSION

    ds.PixelRepresentation = 0
    ds.PixelIntensityRelationship = 'LIN'
    ds.PixelIntensityRelationshipSign = 1

    ds.GantryAngle = gantry_angle
    ds.BeamLimitingDeviceAngle = beam_limiting_device_angle
    ds.PatientSupportAngle = patient_support_angle

    ds.TableTopVerticalPosition = 0.0
    ds.TableTopLongitudinalPosition = 20.0
    ds.TableTopLateralPosition = 0.0
    ds.TableTopPitchAngle = 0.0
    ds.TableTopRollAngle = 0.0

    exposure_dataset = dicom.Dataset()
    exposure_dataset.KVP = 6000.0
    exposure_dataset.ExposureTime = 1
    exposure_dataset.MetersetExposure = 100

    beam_limiting_device_x = dicom.Dataset()
    if leaf_jaw_x_positions[0] == -1 * leaf_jaw_x_positions[1]:
        beam_limiting_device_x.RTBeamLimitingDeviceType = 'X'
    else:
        beam_limiting_device_x.RTBeamLimitingDeviceType = 'ASYMX'
    beam_limiting_device_x.NumberOfLeafJawPairs = 1
    beam_limiting_device_x.LeafJawPositions = leaf_jaw_x_positions

    beam_limiting_device_y = dicom.Dataset()
    if leaf_jaw_y_positions[0] == -1 * leaf_jaw_y_positions[1]:
        beam_limiting_device_y.RTBeamLimitingDeviceType = 'Y'
    else:
        beam_limiting_device_y.RTBeamLimitingDeviceType = 'ASYMY'
    beam_limiting_device_y.NumberOfLeafJawPairs = 1
    beam_limiting_device_y.LeafJawPositions = leaf_jaw_y_positions

    exposure_dataset.GantryAngle = gantry_angle
    exposure_dataset.TableTopVerticalPosition = ds.TableTopVerticalPosition
    exposure_dataset.TableTopLongitudinalPosition = ds.TableTopLongitudinalPosition
    exposure_dataset.TableTopLateralPosition = ds.TableTopLateralPosition
    exposure_dataset.TableTopPitchAngle = ds.TableTopPitchAngle
    exposure_dataset.TableTopRollAngle = ds.TableTopRollAngle
    exposure_dataset.BeamLimitingDeviceSequence = dicom.Sequence([beam_limiting_device_x, beam_limiting_device_y])

    ds.ExposureSequence = dicom.Sequence([exposure_dataset])
    ds.IsocenterPosition = [0.0, 0.0, 0.0]

    ds.save_as(file_name)