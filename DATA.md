# Data and imports

Each live record carries a source URL, publication date when known, retrieval date, availability date and verification status. Dates use YYYY-MM-DD. Availability means the earliest date the observation can be used in a point-in-time screen. If a publication date is unknown, use the date the source was actually retrieved. Never backdate a record without evidence.

The live companies table is the complete [DSE listed-securities directory](https://www.dse.com.bd/companies), including shares, mutual funds, corporate bonds, debentures and treasury bonds. The daily DSE page supplies the EOD date, last price, daily change, volume, market capitalisation, P/E and dividend yield. Its records are marked extracted and keep the DSE EOD date and retrieval date separately. DSE Intelligence supplies bulk company metrics, calculated health flags and daily index/breadth data; its API identifies dsebd.org as the source. Those are third-party extracted summaries. Company metrics are not audited financial statements, and health scores are not official DSE ratings. Saved issuer financial records cover Square Pharmaceuticals and Beacon Pharmaceuticals; the Beacon rows are rounded company highlights, not a complete statement. The current exchange scope is DSE; CSE-only listings are not included.

The dashboard reads only the published-source records in data/live. Reviewed means a person compared a transcription with the cited source. Extracted means a parser read the source and the result awaits review. Official-list identifies a release title and link taken from an official list. Import validation rejects sample records and requires provenance.

## Manual import

1. Copy a CSV header from templates into a new CSV file.
2. Enter only figures you can verify. Leave unknown numeric fields blank.
3. Record the source and dates on each row. Use standalone or consolidated consistently in the basis field.
4. In the project folder run the import command below, replacing the file path and table name.

~~~powershell
.\.venv\Scripts\python.exe -m bdsi.import_data financials path\to\financials.csv
~~~

Import companies first, then financials, prices, evidence or disclosures as needed. Other supported tables are market, sectors and economy. Imports preserve existing records and reject conflicting keys. A revised financial observation needs a later available_on date.

## Field notes

- Financial amounts are BDT. Per-share values are BDT per share. Capex is a positive outflow.
- Interest debt means interest-bearing debt. Total liabilities are not a substitute.
- Quotes contain DSE end-of-day price, change, volume, market cap, P/E and dividend yield. Price rows retain a close and volume for time-series screens.
- Market dates denote the end of the reporting period. Turnover is in BDT billions.
- Sector shares and returns are percentages such as 10.5 for 10.5%.
- Evidence can record audit_opinion, late_filing, regulatory_issue, related_party and competitive_position. Audit values are unqualified, qualified, adverse or disclaimer. Use yes for a documented concern and include an explanatory note.
- Disclosures contain the title, publication date and source link. A blank symbol denotes a market-wide release.
- Company metrics retain the latest reported year alongside the provider's summary ratios. Health flags contain the provider's score, band and signal text.
- Daily market records contain DSEX, DSES, DS30, CDSET and market breadth. The Bangladesh Bank monthly market table is stored separately.

## Source behavior

The daily scheduled job checks the BSEC public release list, refreshes the DSE directory and quotes for every listed security, fetches the DSE Intelligence market summary and CSV exports for fundamentals, health and historical market breadth, and requests per-company annual/interim indicators for at most 60 symbols. The company history queue rotates daily through symbols with available provider metrics; the first full pass takes about a week, and failed symbols are retried on a later pass. Mutual funds remain in the full DSE securities directory but are excluded from this corporate earnings endpoint. The provider's historical market export contains daily breadth and turnover; it does not contain index closes, so historical index values remain blank unless supplied by the daily summary. A normal run uses at most 64 requests against a provider that states a limit of 120 requests per hour per IP. It also checks the Bangladesh Bank market report, Bangladesh Bank economic indicators and Square annual report archive. DSE quote dates advance on trading days, Sunday through Thursday; on exchange holidays and weekends the latest available DSE session remains in force. If a source fails, previous records remain intact and the run is logged. Same-day snapshots are replaced by the newest response from that source; historical price conflicts remain flagged for review. Daily scheduled checks do not create new financial filings or macroeconomic releases; those update when their publishers release them.

Per-company annual and interim records are public-feed indicators, not audited statements. The archive stores EPS, NAV per share, profit, revenue where published, year-end P/E and dividend indicators when available. It retains original provider values and source URLs. If a provider revises a period, the new observation is appended with its retrieval date so point-in-time views can distinguish the newer value.

Beacon's five-year summary is a manually transcribed, rounded historical snapshot. Its company updates require manual review and import. The Square summary is standalone. The Beacon summary is labelled company highlights and should not be compared directly with a different reporting basis.

The market data feed returns up to 1,000 daily price observations per symbol. Historical prices are assigned their trading dates for point-in-time backtests. Market indicator records use the date retrieved because their original publication dates are not provided by the feed. The company universe is current and may not contain delisted companies, so historical backtests can have survivorship bias. Check the linked DSE company profile when validating an indicator. Do not import invented prices. Original source and retrieval dates remain attached to every row.
