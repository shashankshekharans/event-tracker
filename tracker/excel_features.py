"""Add PivotTables, PivotCharts and slicers by driving the installed Microsoft Excel.

openpyxl cannot write pivots or slicers, so the refresh opens the finished workbook
in a hidden Excel instance and adds them. Without Excel (or on failure) the workbook
keeps its formula dashboard and nothing else changes.
"""

from __future__ import annotations

from pathlib import Path

XL_DATABASE, XL_ROW, XL_COLUMN, XL_PAGE = 1, 1, 2, 3
XL_COUNT = -4112
XL_COLUMN_STACKED, XL_BAR_STACKED, XL_PIE, XL_COLUMN_CLUSTERED = 52, 58, 5, 51
ANALYSIS_SHEET = "Pivot Analysis"


RPC_CALL_REJECTED = -2147418111  # Excel is busy; the call can be repeated


def _when_ready(call, attempts: int = 30, pause: float = 1.0):
    """Repeat a COM call while Excel reports that it is busy (common just after opening a file)."""
    import time

    for _ in range(attempts - 1):
        try:
            return call()
        except Exception as error:
            if not error.args or error.args[0] != RPC_CALL_REJECTED:
                raise
            time.sleep(pause)
    return call()


def _bgr(hex_color: str) -> int:
    red, green, blue = (int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    return red + (green << 8) + (blue << 16)


SERIES_COLORS = {name: _bgr(color) for name, color in {
    "GREEN": "3C9D73", "AMBER": "E0A030", "RED": "C8524B", "UNKNOWN": "9AA7B4",
    "High": "1F6E5A", "Medium": "E0A030", "Low": "9AA7B4",
    "Delhi NCR": "17324D", "Mumbai": "167D82", "Bengaluru": "6FA8B8", "Kolkata": "7B5EA7",
    "OPEN": "3C9D73", "UPCOMING": "167D82", "LEAD": "E0A030", "CLOSED": "C8524B",
}.items()}
SLICER_FIELDS = ["Region", "Suitability", "Priority", "Verification", "Sector", "Event type", "Shortlist", "Month"]


def _pivot(workbook, cache, sheet, cell, name, rows, columns, value_field, title, page=None):
    sheet.Cells(cell[0] - 1, cell[1]).Value = title
    sheet.Cells(cell[0] - 1, cell[1]).Font.Bold = True
    table = cache.CreatePivotTable(TableDestination=sheet.Cells(*cell), TableName=name)
    for field in rows:
        table.PivotFields(field).Orientation = XL_ROW
    for field in columns:
        table.PivotFields(field).Orientation = XL_COLUMN
    if page:
        field_name, item = page
        field = table.PivotFields(field_name)
        field.Orientation = XL_PAGE
        try:
            field.CurrentPage = item
        except Exception:
            pass
    table.AddDataField(table.PivotFields(value_field), "Count", XL_COUNT)
    table.RowAxisLayout(1)  # tabular
    table.TableStyle2 = "PivotStyleLight16"
    table.NullString = "0"
    return table


def _chart(sheet, table, chart_type, left, top, width, height, title):
    shape = sheet.Shapes.AddChart2(-1, chart_type, left, top, width, height)
    chart = shape.Chart
    chart.SetSourceData(table.TableRange1)
    chart.HasTitle = True
    chart.ChartTitle.Text = title
    chart.HasLegend = True
    chart.Legend.Position = -4107  # bottom
    for index in range(1, chart.SeriesCollection().Count + 1):
        series = chart.SeriesCollection(index)
        color = SERIES_COLORS.get(str(series.Name).strip())
        if color is not None:
            series.Format.Fill.ForeColor.RGB = color
    try:
        chart.ShowAllFieldButtons = False
    except Exception:
        pass
    return chart


def add_excel_features(path: Path) -> str | None:
    """Return None on success, or a short message explaining why the features were skipped.

    Excel works on a temporary copy outside any synced folder, so AutoSave (OneDrive, SharePoint)
    cannot store a half-finished workbook; the copy replaces ``path`` only when every step succeeds.
    """
    import shutil
    import tempfile

    try:
        import pythoncom  # noqa: F401
        import win32com.client  # noqa: F401
    except ImportError:
        return "Excel pivots and slicers skipped: pywin32 is not installed (pip install pywin32)."
    with tempfile.TemporaryDirectory(prefix="event-tracker-", ignore_cleanup_errors=True) as folder:
        work = Path(folder) / path.name
        shutil.copy2(path, work)
        message = _add_features_in_excel(work)
        if message is None:
            shutil.copy2(work, path)
        return message


def _add_features_in_excel(path: Path) -> str | None:
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    excel = workbook = None
    try:
        try:
            excel = win32com.client.DispatchEx("Excel.Application")
        except Exception:
            return "Excel pivots and slicers skipped: Microsoft Excel is not available on this computer."
        excel.Visible = False
        excel.DisplayAlerts = False
        excel.ScreenUpdating = False
        _when_ready(lambda: excel.Workbooks.Open(str(path.resolve())))
        workbook = _when_ready(lambda: excel.Workbooks(excel.Workbooks.Count))
        dashboard = _when_ready(lambda: workbook.Worksheets("Dashboard"))
        analysis = workbook.Worksheets.Add(None, dashboard)  # (Before, After): keywords are ignored late-bound
        analysis.Name = ANALYSIS_SHEET
        analysis.Tab.Color = 0x827D16  # BGR of 167D82
        excel.ActiveWindow.DisplayGridlines = False

        events = workbook.PivotCaches().Create(SourceType=XL_DATABASE, SourceData="EventSchedule", Version=6)
        upcoming = ("Status", "Upcoming")
        # Two stacks of pivots; the second starts two columns right of the widest pivot in the first.
        cursor = {"left": [5, 2], "right": [5, None]}
        built = []

        def place(stack, *args, **kwargs):
            if cursor[stack][1] is None:
                cursor[stack][1] = max(t.TableRange2.Column + t.TableRange2.Columns.Count for t in built) + 2
            table = _pivot(workbook, *args[:1], analysis, tuple(cursor[stack]), *args[1:], **kwargs)
            cursor[stack][0] = table.TableRange2.Row + table.TableRange2.Rows.Count + 4
            built.append(table)
            return table

        month_region = place("left", events, "ptMonthRegion", ["Month"], ["Region"], "Event",
                             "Upcoming events by month and region", upcoming)
        verification = place("left", events, "ptVerification", ["Verification"], ["Priority"], "Event",
                             "Upcoming events by verification and priority", upcoming)
        industry = place("left", events, "ptSector", ["Sector"], ["Suitability"], "Event",
                         "Upcoming events by sector and suitability", upcoming)
        speakers = workbook.PivotCaches().Create(SourceType=XL_DATABASE, SourceData="SpeakerLeads", Version=6)
        routes = place("right", speakers, "ptSpeakerRoutes", ["Route"], ["Status"], "Opportunity",
                       "Speaker routes by type and status")
        leaders = workbook.PivotCaches().Create(SourceType=XL_DATABASE, SourceData="LeadershipOpportunities", Version=6)
        place("right", leaders, "ptAwards", ["Category"], ["Route"], "Opportunity",
              "Award and CEO leads by category and route")
        city = place("right", events, "ptCity", ["City"], [], "Event", "Upcoming events by city", upcoming)
        for cache in (events, speakers, leaders):
            cache.RefreshOnFileOpen = True
        analysis.Columns("B:Z").AutoFit()

        # Slicers and pivot charts on the Dashboard, to the right of the formula tiles.
        for chart in list(dashboard.ChartObjects()):
            chart.Delete()  # pivot charts below replace the static formula chart
        left0 = dashboard.Columns("N").Left
        top0 = dashboard.Rows(2).Top
        slicer_width, slicer_height, gap = 140, 160, 8
        event_tables = [month_region, industry, verification, city]
        for index, field in enumerate(SLICER_FIELDS):
            cache = workbook.SlicerCaches.Add2(month_region, field)
            for table in event_tables[1:]:
                cache.PivotTables.AddPivotTable(table)
            column, row = index % 4, index // 4
            slicer = cache.Slicers.Add(dashboard)
            slicer.Name = f"sl{field.replace(' ', '')}"
            slicer.Caption = field
            slicer.Top = top0 + row * (slicer_height + gap)
            slicer.Left = left0 + column * (slicer_width + gap)
            slicer.Width, slicer.Height = slicer_width, slicer_height
            slicer.Style = "SlicerStyleLight1"
        charts_top = top0 + 2 * (slicer_height + gap) + 10
        below = dashboard.Rows(28).Top
        _chart(dashboard, month_region, XL_COLUMN_STACKED, dashboard.Columns("B").Left, below, 560, 280,
               "Upcoming events by month and region")
        _chart(dashboard, industry, XL_BAR_STACKED, dashboard.Columns("B").Left, below + 290, 560, 340,
               "Sector and suitability")
        _chart(dashboard, verification, XL_COLUMN_CLUSTERED, left0, charts_top, 580, 280, "Verification and priority")
        _chart(dashboard, routes, XL_BAR_STACKED, left0, charts_top + 290, 580, 220, "Speaker routes by type and status")
        dashboard.Activate()
        workbook.Worksheets("Start Here").Activate()
        workbook.Save()
        return None
    except Exception as error:  # keep the openpyxl workbook if Excel automation fails
        import traceback
        frame = [f for f in traceback.extract_tb(error.__traceback__) if f.filename.endswith('excel_features.py')][-1]
        return f"Excel pivots and slicers skipped (line {frame.lineno}: {frame.line}): {error}"
    finally:
        if workbook is not None:
            try:
                workbook.Close(SaveChanges=False)
            except Exception:
                pass
        if excel is not None:
            try:
                excel.Quit()
            except Exception:
                pass
        pythoncom.CoUninitialize()
