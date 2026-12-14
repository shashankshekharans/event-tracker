# Event Tracker

A promising event lands in your inbox. The audience looks right. The venue is within reach. There might even be a stage for your next big idea. You are ready to put it on the calendar - until someone notices the brochure is from last year.

**Event Tracker turns that moment of doubt into a better decision.** It gives anyone researching events a calendar they can question: open a listing, follow its dates to the source and decide whether it deserves a visit, a stall, a speaker pitch or an award entry. Mark the promising ones in Excel and share a shortlist others can inspect for themselves.

**[Download the populated workbook](docs/Event_Tracker.xlsx?raw=true)** · [Project plan](PRODUCT_PLAN.md) · [Developer handoff](AGENTS.md) · [14 December 2026 update notes](docs/release_2026-12-14.md)

## Inside the workbook

The 14 December 2026 edition covers all of India from December 2026 through 2028, with particular attention to Delhi NCR, warehousing, transport and e-commerce.

| Open this tab | When you want to… |
| --- | --- |
| Start Here | Jump to any tab and read the weekly routine. |
| Dashboard | See the headline numbers, the monthly pipeline by region and the pivot charts. Click a slicer (Region, Suitability, Priority, Verification, Sector, Event type, Shortlist, Month) to filter every chart at once. |
| Pivot Analysis | Drill into the pivot tables behind the charts: month by region, verification by priority, sector by suitability, city, speaker routes and award categories. |
| Events | Work one master table of 281 editions: 130 upcoming, 14 ended and 137 with dates still to be announced. The Verification column separates 41 organizer-confirmed and 41 previously recorded upcoming dates from 48 auto leads that still need an organizer check. |
| Speaker Opportunities | Evaluate 84 routes to a stage: eight published calls, four call-for-speaker pages found by the scanner and 72 upcoming conferences whose programmes may take a speaker. |
| Awards and CEO Opportunities | Explore 149 leads: 36 curated awards, rankings, competitions and CEO platforms, 105 award or nomination pages found by the scanner and eight award events. |
| Source Health and Data Dictionary | See which registered sources were scanned, what each produced and which are refused by their terms or robots.txt; look up any label. |

A practical first move is to click **Delhi NCR** and **GREEN** on the Dashboard slicers, then open **Events**, filter **Status** to Upcoming and set **Shortlist** to **Yes** on the editions worth pursuing. Speaker routes and award leads have their own Shortlist column, so the team can pursue a panel even when it passes on an exhibition stall.

## Run your weekly working copy

The download above is a preview. For a working copy that keeps shortlist marks across refreshes, generate the workbook and its matching SQLite database together. From the repository root on Windows with Python 3.12 and Microsoft Excel installed:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m tracker.cli update
.\.venv\Scripts\python -m tracker.cli status
```

`update` runs the whole weekly pipeline: it scans the enabled sources, reads dates from new candidate pages and embassy trade-fair calendars, then refreshes the workbook. A full scan of 105 enabled sources takes about 30 minutes because each site is visited slowly and only where its robots.txt allows. To rebuild the workbook from data you already have, run `refresh` instead.

Open **Event_Tracker.xlsx** in the project folder. Save and close it before each refresh; the command stops with a message if Excel still has it open. Refresh reads your shortlist marks, writes a backup to data/Event_Tracker.previous.xlsx and rebuilds every tab. The installed Excel then adds the pivot tables, pivot charts and slicers on a temporary copy, so OneDrive AutoSave never stores a half-built workbook. Without Excel, or with `--no-excel`, the workbook keeps its formula dashboard and chart. Keep the working workbook and **data/events.sqlite** together when moving between computers.

## Find the next event

[The source registry](config/source_pages.json) lists 203 sources: exhibition organizers, venues, industry associations, chambers, business media, award programmes, embassy trade-fair calendars and event directories. The collector crawls only the 105 sources whose access review allowed it, checks robots.txt for every page and keeps call-for-speaker and award links as opportunities. To review newly added sources, run:

```powershell
.\.venv\Scripts\python -m tracker.cli review-sources
```

The review enables a source only when its page loads, robots.txt permits the AAJEventResearch agent and no linked terms page restricts automated collection. Sites whose terms refuse automated collection are recorded as refused; 66 sources whose pages could not be reached wait for a person to supply a working URL.

Auto leads carry the label **Auto lead** and the date certainty **AUTO-EXTRACTED FROM LISTING**. Confirm the edition, city and dates with the organizer before booking, then move the record into [the event records](data/verified_events.json). Suitability is a keyword hint: GREEN fits ambient, non-perishable lines, AMBER needs a product check (leather, food, cold chain) and RED is a restricted focus.

For a separate personal research pass on directory pages you open yourself, install the optional browser package and launch the local capture tool:

```powershell
.\.venv\Scripts\python -m pip install -r requirements-personal.txt
.\.venv\Scripts\python -m tracker.personal_capture --site 10times --url https://10times.com/newdelhi-in/tradeshows
.\.venv\Scripts\python -m tracker.personal_capture --site whr --url https://gtm.whr.ai/
```

The script opens visible Chrome and waits for you to navigate. Sign in to WHR with your own account if needed. Press Enter to capture each listing page and `q` to finish. It saves dated links and its browser profile only under ignored `data/personal_capture/`. A direct browser check reached a 10times challenge and a WHR sign-in page; the tool does not work around either. Captured links are unverified leads, so check the organizer before adding an event to the public tracker.

The [event records](data/verified_events.json), [speaker calls](data/speaker_opportunities.json) and [leadership opportunities](data/leadership_opportunities.json) feed the workbook together with the scanner's [staged candidates](data/discovered_candidates.json) and [auto leads](data/event_leads.json). Reaching 200 organizer-confirmed upcoming events remains a research goal; verifying the 47 auto leads is the fastest route toward it.

---

<div align="center">

### Made by Shashank

<a href="https://github.com/shashankshekharans"><img alt="GitHub: shashankshekharans" src="https://img.shields.io/badge/GitHub-shashankshekharans-24292f?logo=github&logoColor=white"></a>
<a href="https://www.instagram.com/shashankshekharans/"><img alt="Instagram: shashankshekharans" src="https://img.shields.io/badge/Instagram-shashankshekharans-c13584?logo=instagram&logoColor=white"></a>
<a href="https://x.com/SHASHANK_ANS"><img alt="X: SHASHANK_ANS" src="https://img.shields.io/badge/X-SHASHANK__ANS-000000?logo=x&logoColor=white"></a>

<sub>Built for curious teams and independent researchers with free tools: Python, SQLite, openpyxl, pdfplumber and GitHub.</sub>

</div>
