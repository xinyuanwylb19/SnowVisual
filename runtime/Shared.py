# Created on Dec 27, 2026, Author: Xinyuan Wei.
# Parameters, texts and long steps that the calculation files of SnowVisual use, for the web version.
# It takes the place of Shared.py of the desktop app, whose windows a browser does not have. The names and the values are those of the desktop app.
# SWE_Model.py, Data_Files.py and Online_Data.py are the files of the desktop app without any change.
import time

# -----------------------------------------------------------------------------
# Parameters.
# -----------------------------------------------------------------------------
Version = "1.0.0"
Release_Date = "25 October 2026"
# The app keeps the files that it downloads in the memory of the page, so that each file is downloaded once. They are gone when the page is closed.
Download_Folder = "/work/downloads"
# The year of a map or a table is the number from 1900 to 2099 in its file name.
Year_Pattern = r"(?<!\d)(?:19|20)\d{2}"
# No snowpack has more SWE than this (m w.e.). A map or a table with larger values has another unit, such as mm, or a value for no data that the file does not name.
Swe_Limit = 20
# SWE range (m w.e.) of an empty plot.
Swe_Min = 0
Swe_Max = 7
# Seconds between two progress notes, and between two looks at the Stop button. Each of them is a message between the page and the calculation, which takes a little time.
Report_Interval = 0.05
Check_Interval = 0.25

# Degrees with the hemisphere letter, such as 134.25°W.
def degrees(value, sides, digits = None):
    number = f"{abs(value):g}" if digits is None else f"{abs(value):.{digits}f}"
    return number + "°" + (sides[0] if value < 0 else sides[1])

# -----------------------------------------------------------------------------
# Long steps.
# -----------------------------------------------------------------------------
# An error that the user can act on, such as a file that cannot be read or a download that fails. Its text is shown as it is, so it is a full sentence.
class Data_Error(Exception):
    pass
# Raised inside a long step when the user has stopped it.
class Stopped(Exception):
    pass
# A long step runs in a worker, a program next to the page, so that the page stays in use. The work calls task.report(text, share) to show its progress,
# with the share done from 0 to 1, or -1 when that is unknown, and task.check() often, which ends the work when the user has stopped it.
# Send gives a note to the page, and asked tells whether the user has pressed Stop.
class Task:
    def __init__(self, send, asked):
        self.send, self.asked, self.sent, self.looked = send, asked, 0, time.time()
    def report(self, text, share = -1):
        now = time.time()
        if now - self.sent >= Report_Interval:
            self.sent = now
            self.send(text, float(share))
    def check(self):
        now = time.time()
        if now - self.looked >= Check_Interval:
            self.looked = now
            if self.asked():
                raise Stopped()
# The same step without a page, for the functions that are also used outside the app. It reports nothing and is never stopped.
class Quiet_Task:
    def report(self, text, share = -1):
        pass
    def check(self):
        pass
