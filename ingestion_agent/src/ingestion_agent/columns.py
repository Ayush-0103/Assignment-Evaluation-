"""Column names observed on the real platform export, named by what they hold.

These are plain data facts about the workbook, not a copy of any other project's
code - the header text is dictated by the platform, not by us.
"""

from __future__ import annotations

STUDENT_NAME = "Student Name"
STUDENT_EMAIL = "Student Email id"
STUDENT_ID = "Student Unique id"
STUDENT_PHONE = "Student Phone"
STUDENT_PROFILE = "Student Profile"
GENDER = "Gender"
ORG = "Org Name (College/Startup/Org)"
COHORT = "Cohort"
TFSPOC = "TFSPOC"
PS_NAME = "Problem Statement Name"
PS_ID = "Problem Statement Id"
TEAM_NAME = "Team Name"
STATUS = "Status"
STAGE = "Submission Stage"
SUBMISSION_NAME = "Submission Name"
SUBMITTED_FILE = "Submitted File"
SUBMITTED_LINK = "Submitted Github Link"  # mislabelled by the platform export; holds the real work link
COMMENTS = "Submitted Assignment Comments"

# Columns a row must have a value in to be usable for ingestion.
REQUIRED = (STUDENT_ID, PS_NAME, PS_ID, TEAM_NAME, SUBMISSION_NAME, SUBMITTED_LINK)

# Columns that identify a student/problem statement, where Excel's automatic
# type-guessing (text -> number) risks losing information such as leading zeros.
ID_COLUMNS = (STUDENT_ID, PS_ID)

# The anchor column used to locate the header row when scanning the sheet.
HEADER_ANCHOR = STUDENT_NAME
