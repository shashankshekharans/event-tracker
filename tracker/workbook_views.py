"""Excel styling, the Start Here guide and the formula-driven Dashboard."""

import math
from datetime import date

from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.hyperlink import Hyperlink
from openpyxl.worksheet.table import Table, TableStyleInfo

PENDING_SHEET = "Dates Pending"  # retired sheet; still read for marks in older workbooks
EVENTS_SHEET = "Events"
SPEAKER_SHEET = "Speaker Opportunities"
LEADERSHIP_SHEET = "Awards and CEO Opportunities"
DASHBOARD_SHEET = "Dashboard"

INK = "17324D"
TEXT = "203349"
MUTED = "51667C"
TEAL = "167D82"
LINK = "086E80"
FONT = "Arial"
FILLS = {
    "GREEN": "D5EFE3", "AMBER": "FBE7C2", "RED": "F6D3D1", "UNKNOWN": "E8ECF0",
    "High": "D5EFE3", "Medium": "FBEFD3", "Low": "EEF1F4",
    "Upcoming": "DCEFF5", "Ended": "ECEEF1", "Date TBA": "F4ECDC",
    "OPEN": "D5EFE3", "UPCOMING": "DCEFF5", "LEAD": "FBEFD3", "CLOSED": "ECEEF1",
}


def excel_date(value):
    try:
        return date.fromisoformat(value) if value else None
    except (TypeError, ValueError):
        return value


def _fill(color):
    return PatternFill("solid", fgColor=color, bgColor=color)


def format_table(sheet, name, widths, *, freeze="A2", hidden=(), links=(), shortlist=False, color=TEAL,
                 badges=(), formula_columns=()):
    """Style a header-row table, add a filterable Excel table and its validations."""
    sheet.sheet_view.showGridLines = False
    sheet.sheet_properties.tabColor = color
    sheet.freeze_panes = freeze
    sheet.sheet_view.zoomScale = 90
    sheet.row_dimensions[1].height = 32
    for index, width in enumerate(widths, 1):
        dimension = sheet.column_dimensions[get_column_letter(index)]
        dimension.width = width
        dimension.hidden = index in hidden
    for cell in sheet[1]:
        cell.font = Font(name=FONT, size=10, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=INK)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for row in sheet.iter_rows(min_row=2, max_row=sheet.max_row):
        lines = 1
        for cell in row:
            index = cell.column
            if cell.data_type == "f" and index not in formula_columns:
                cell.data_type = "s"  # scraped text starting with "=" stays text
            cell.font = Font(name=FONT, size=10, color=TEXT)
            cell.alignment = Alignment(vertical="center", wrap_text=index not in links)
            if isinstance(cell.value, date):
                cell.number_format = "dd mmm yyyy"
            if index in links and isinstance(cell.value, str) and cell.value.startswith(("https://", "http://")):
                cell.hyperlink = cell.value
                cell.font = Font(name=FONT, size=10, color=LINK, underline="single")
            elif index not in hidden and isinstance(cell.value, str) and index <= len(widths):
                lines = max(lines, math.ceil(len(cell.value) / max(1, widths[index - 1] - 3)))
        if row:
            sheet.row_dimensions[row[0].row].height = min(66, max(22, lines * 13 + 6))
    last = sheet.max_row
    if last > 1:
        table = Table(displayName=name, ref=f"A1:{get_column_letter(sheet.max_column)}{last}")
        table.tableStyleInfo = TableStyleInfo(name="TableStyleLight9", showRowStripes=True)
        sheet.add_table(table)
    if shortlist and last > 1:
        region = f"B2:B{max(last, 2)}"
        validation = DataValidation(type="list", formula1='"Yes,No"', showErrorMessage=True, allow_blank=True)
        validation.error = "Choose Yes or No."
        sheet.add_data_validation(validation)
        validation.add(region)
        sheet.conditional_formatting.add(region, CellIsRule(operator="equal", formula=['"Yes"'],
                                                            fill=_fill("BDEBDD"), font=Font(bold=True, color="0B5D45")))
    for column in badges:
        letter = get_column_letter(column)
        region = f"{letter}2:{letter}{max(last, 2)}"
        for label, color in FILLS.items():
            sheet.conditional_formatting.add(region, CellIsRule(operator="equal", formula=[f'"{label}"'], fill=_fill(color)))


def add_navigation(workbook, counts, refreshed: date):
    sheet = workbook.create_sheet("Start Here", 0)
    sheet.sheet_view.showGridLines = False
    sheet.sheet_properties.tabColor = INK
    for column, width in zip("ABCD", (4, 36, 11, 92)):
        sheet.column_dimensions[column].width = width
    sheet["B2"] = "Event Tracker"
    sheet["B2"].font = Font(name=FONT, size=18, bold=True, color=INK)
    sheet["B3"] = f"Events, speaker routes and award leads across India · refreshed {refreshed:%d %b %Y}"
    sheet["B3"].font = Font(name=FONT, size=10, color=MUTED)
    sections = [
        (DASHBOARD_SHEET, "Headline numbers, monthly pipeline and slicers. Click a slicer to filter every chart on the page."),
        (EVENTS_SHEET, "Every event edition in one table. Filter Status to Upcoming, Verification to Organizer confirmed, Region or Suitability. Auto leads come from registered sources and need organizer confirmation."),
        (SPEAKER_SHEET, "Published speaker calls, call-for-speaker pages found by the scanner, and upcoming conferences whose programmes can take speakers."),
        (LEADERSHIP_SHEET, "Awards, rankings, case competitions and CEO platforms, with the next action for each."),
        ("Source Health", "Which registered sources were scanned, what they produced and which are refused by their terms or robots.txt."),
        ("Data Dictionary", "What each label and column means."),
    ]
    for index, (name, description) in enumerate(sections, 6):
        link = sheet.cell(index, 2, name)
        link.hyperlink = Hyperlink(ref=link.coordinate, location=f"'{name}'!A1", display=name)
        link.font = Font(name=FONT, size=10, bold=True, color=LINK, underline="single")
        count = sheet.cell(index, 3, counts.get(name))
        count.number_format = "#,##0"
        count.font = Font(name=FONT, size=10, bold=True, color=INK)
        sheet.cell(index, 4, description).alignment = Alignment(vertical="center", wrap_text=True)
        sheet.cell(index, 4).font = Font(name=FONT, size=10, color=TEXT)
        sheet.row_dimensions[index].height = 34
        for cell in sheet[index][1:4]:
            cell.fill = PatternFill("solid", fgColor="EAF2F6" if index % 2 == 0 else "F5F8FA")
    steps = [
        ("Weekly routine", "1) Save and close this workbook. 2) Run the refresh command. 3) Reopen, check Dashboard, then work the Upcoming leads."),
        ("Shortlisting", "Choose Yes in a Shortlist column on Events, Speaker Opportunities or Awards. Marks survive every refresh."),
        ("Auto leads", "A lead's dates come from a listing or calendar. Open its Source URL and confirm with the organizer before booking."),
        ("Suitability", "GREEN fits eligible product lines; AMBER needs a product check (leather, food, cold chain); RED is a restricted focus."),
    ]
    for offset, (label, text) in enumerate(steps):
        row = 14 + offset
        sheet.cell(row, 2, label).font = Font(name=FONT, size=10, bold=True, color=INK)
        sheet.cell(row, 4, text).alignment = Alignment(wrap_text=True, vertical="top")
        sheet.cell(row, 4).font = Font(name=FONT, size=10, color=TEXT)
        sheet.row_dimensions[row].height = 30
    workbook.active = 0


def _tile(sheet, row, column, label, formula, color):
    border = Side(style="thin", color="D5DDE5")
    top, left = sheet.cell(row, column), sheet.cell(row + 1, column)
    sheet.merge_cells(start_row=row, start_column=column, end_row=row, end_column=column + 1)
    sheet.merge_cells(start_row=row + 1, start_column=column, end_row=row + 1, end_column=column + 1)
    top.value = label
    top.font = Font(name=FONT, size=9, bold=True, color=MUTED)
    top.alignment = Alignment(horizontal="left", vertical="bottom", indent=1)
    left.value = formula
    left.number_format = "#,##0"
    left.font = Font(name=FONT, size=22, bold=True, color=color)
    left.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    for r in (row, row + 1):
        for c in (column, column + 1):
            cell = sheet.cell(r, c)
            cell.fill = PatternFill("solid", fgColor="F5F8FA")
            cell.border = Border(top=border if r == row else None, bottom=border if r == row + 1 else None,
                                 left=border if c == column else None, right=border if c == column + 1 else None)


def add_dashboard(workbook, months: list[str], regions: list[str], refreshed: date):
    """KPI tiles and summary tables built from formulas over the Events table."""
    sheet = workbook.create_sheet(DASHBOARD_SHEET, 1)
    sheet.sheet_view.showGridLines = False
    sheet.sheet_properties.tabColor = TEAL
    sheet.sheet_view.zoomScale = 90
    for index in range(1, 30):
        sheet.column_dimensions[get_column_letter(index)].width = 13
    sheet.column_dimensions["A"].width = 2
    sheet["B2"] = "Event pipeline"
    sheet["B2"].font = Font(name=FONT, size=18, bold=True, color=INK)
    sheet["B3"] = f"Refreshed {refreshed:%d %b %Y}. Counts update when you change Shortlist marks."
    sheet["B3"].font = Font(name=FONT, size=10, color=MUTED)
    ev = "EventSchedule"
    tiles = [
        ("UPCOMING EVENTS", f'=COUNTIFS({ev}[Status],"Upcoming")', INK),
        ("NEXT 90 DAYS", f'=COUNTIFS({ev}[Status],"Upcoming",{ev}[Start date],"<="&TODAY()+90)', INK),
        ("DELHI NCR UPCOMING", f'=COUNTIFS({ev}[Status],"Upcoming",{ev}[Region],"Delhi NCR")', INK),
        ("ORGANIZER CONFIRMED", f'=COUNTIFS({ev}[Status],"Upcoming",{ev}[Verification],"Organizer confirmed")+COUNTIFS({ev}[Status],"Upcoming",{ev}[Verification],"Previously recorded")', "0B5D45"),
        ("LEADS TO VERIFY", f'=COUNTIFS({ev}[Status],"Upcoming",{ev}[Verification],"Auto lead")', "9A6412"),
        ("SHORTLISTED EVENTS", f'=COUNTIFS({ev}[Shortlist],"Yes")', "0B5D45"),
        ("SPEAKER ROUTES", "=ROWS(SpeakerLeads[Opportunity ID])", INK),
        ("AWARD & CEO LEADS", "=ROWS(LeadershipOpportunities[Opportunity ID])", INK),
    ]
    for index, (label, formula, color) in enumerate(tiles):
        row = 5 + (index // 4) * 3
        column = 2 + (index % 4) * 3
        _tile(sheet, row, column, label, formula, color)

    header_font = Font(name=FONT, size=10, bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor=INK)
    start = 12
    sheet.cell(start - 1, 2, "Upcoming events by month and region").font = Font(name=FONT, size=11, bold=True, color=INK)
    headers = ["Month"] + regions + ["Total"]
    for offset, label in enumerate(headers):
        cell = sheet.cell(start, 2 + offset, label)
        cell.font, cell.fill = header_font, header_fill
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
    sheet.row_dimensions[start].height = 30
    for r, month in enumerate(months, 1):
        row = start + r
        sheet.cell(row, 2, month).font = Font(name=FONT, size=10, color=TEXT)
        for c, region in enumerate(regions, 1):
            criteria = f'{ev}[Region],"{region}"' if region != "Other India" else \
                ",".join(f'{ev}[Region],"<>{name}"' for name in regions if name != "Other India")
            sheet.cell(row, 2 + c, f'=COUNTIFS({ev}[Status],"Upcoming",{ev}[Month],"{month}",{criteria})')
        first, last_col = get_column_letter(3), get_column_letter(2 + len(regions))
        sheet.cell(row, 3 + len(regions), f"=SUM({first}{row}:{last_col}{row})").font = Font(name=FONT, bold=True, color=INK)
        for c in range(3, 4 + len(regions)):
            sheet.cell(row, c).alignment = Alignment(horizontal="center")
            if c < 3 + len(regions):
                sheet.cell(row, c).font = Font(name=FONT, size=10, color=TEXT)
    end = start + len(months)
    chart = BarChart()
    chart.type, chart.grouping, chart.overlap = "col", "stacked", 100
    chart.title = "Upcoming events by month"
    chart.y_axis.title, chart.x_axis.title = "Events", None
    chart.height, chart.width = 8.5, 22
    chart.add_data(Reference(sheet, min_col=3, max_col=2 + len(regions), min_row=start, max_row=end), titles_from_data=True)
    chart.set_categories(Reference(sheet, min_col=2, min_row=start + 1, max_row=end))
    sheet.add_chart(chart, f"B{end + 3}")

    side = 3 + len(regions) + 2
    sheet.cell(start - 1, side, "Upcoming by suitability").font = Font(name=FONT, size=11, bold=True, color=INK)
    for offset, label in enumerate(("Suitability", "Events", "Shortlisted")):
        cell = sheet.cell(start, side + offset, label)
        cell.font, cell.fill = header_font, header_fill
    for r, label in enumerate(("GREEN", "AMBER", "UNKNOWN", "RED"), 1):
        sheet.cell(start + r, side, label).fill = PatternFill("solid", fgColor=FILLS[label])
        sheet.cell(start + r, side + 1, f'=COUNTIFS({ev}[Status],"Upcoming",{ev}[Suitability],"{label}")')
        sheet.cell(start + r, side + 2, f'=COUNTIFS({ev}[Suitability],"{label}",{ev}[Shortlist],"Yes")')
    sheet.cell(start + 6, side, "Upcoming by priority").font = Font(name=FONT, size=11, bold=True, color=INK)
    for offset, label in enumerate(("Priority", "Events", "Shortlisted")):
        cell = sheet.cell(start + 7, side + offset, label)
        cell.font, cell.fill = header_font, header_fill
    for r, label in enumerate(("High", "Medium", "Low"), 1):
        sheet.cell(start + 7 + r, side, label).fill = PatternFill("solid", fgColor=FILLS[label])
        sheet.cell(start + 7 + r, side + 1, f'=COUNTIFS({ev}[Status],"Upcoming",{ev}[Priority],"{label}")')
        sheet.cell(start + 7 + r, side + 2, f'=COUNTIFS({ev}[Priority],"{label}",{ev}[Shortlist],"Yes")')
    sheet.cell(start + 12, side, "Speaker routes by type").font = Font(name=FONT, size=11, bold=True, color=INK)
    for offset, label in enumerate(("Route", "Routes")):
        cell = sheet.cell(start + 13, side + offset, label)
        cell.font, cell.fill = header_font, header_fill
    for r, label in enumerate(("Published call", "Scanned link", "Conference programme"), 1):
        sheet.cell(start + 13 + r, side, label)
        sheet.cell(start + 13 + r, side + 1, f'=COUNTIFS(SpeakerLeads[Route],"{label}")')
    sheet.column_dimensions[get_column_letter(side)].width = 20
    return sheet
