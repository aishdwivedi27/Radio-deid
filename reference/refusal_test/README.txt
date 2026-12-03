Refusal test (not a patient)

REFUSAL_TEST.dcm is an invented DICOM file WITHOUT the synthetic markers
(InstitutionName is not "SYNTHETIC-DEMO", PatientID does not start "DEMO-").
Every value in it is made up; the image is a flat test pattern.

Use it once at install (INSTALL_GUIDE step C8): before the ethics approval is
recorded, drop it into a job. The app must refuse it with:
  "No real patient data may be processed before the ethics approval is recorded."
python -m app demo-figures must refuse this folder too.
