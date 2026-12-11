# Prepare a daily POS export in Power Query

Start with the [daily POS export](../examples/daily-pos-export.csv) and [trading-day ledger](../examples/trading-day-ledger.csv). These are synthetic samples for the two stores in the [opening plan](../examples/multi-location-plan.csv). The POS export has daily sales before tax in CAD and order counts in orders. The ledger uses `Open` and `Closed` for actual trading days.

1. Save the two source files as comma-delimited UTF-8 CSV. Keep one row per store and business date in each file. Use an ISO date or month-first `M/D/YYYY`. Include open days with zero sales in the POS export.
2. In Excel for Microsoft 365, open Power Query from **Data > Get Data**. Create a **Blank Query** and open **Advanced Editor**. Paste the query below and set the two paths to your own files.
3. Select **Close & Load** and save the workbook. Each month, replace the source files with the latest exports for your history year and select **Data > Refresh All**. Keep the workbook for the next refresh.
4. With the query sheet active, save a copy as **CSV UTF-8 (Comma delimited)** named `pos-ready.csv` in the checkout. Keep the period as the decimal separator and keep store IDs as text. If you reopen a CSV in Excel, import its ID column as Text to keep leading zeroes.

See [Power Query in Excel for Mac](https://support.microsoft.com/en-us/excel/import-and-shape-data-in-excel-for-mac-power-query) for the menu and file access steps.

```powerquery
let
    PosPath = "/path/to/daily-pos-export.csv",
    LedgerPath = "/path/to/trading-day-ledger.csv",
    Keys = {"Location", "Business Date"},
    HeaderName = (name as text) as text =>
        let Clean = Text.Lower(Text.Trim(Text.TrimStart(name, Character.FromNumber(65279))), "en-CA") in
            Text.Combine(List.Select(Text.SplitAny(Clean, " #(tab)"), each _ <> ""), " "),
    CellError = (path as text, row as record, column as text, fix as text) =>
        error (path & ", record " & Text.From(row[Record]) & ", column " & column & ". " & fix),
    ReadDaily = (path as text, valueColumn as text) as table =>
        let
            Raw = Csv.Document(File.Contents(path), [Delimiter = ",", Encoding = 65001]),
            Nonblank = Table.SelectRows(Raw, each List.AnyTrue(List.Transform(
                Record.FieldValues(_), (value) => value <> null and Text.Trim(value) <> ""
            ))),
            Headers = Table.TransformColumnNames(Table.PromoteHeaders(Nonblank), HeaderName),
            Fields = {"location id", "date", valueColumn},
            Missing = List.Difference(Fields, Table.ColumnNames(Headers)),
            Columns = if List.IsEmpty(Missing) then Table.SelectColumns(Headers, Fields)
                else error (path & ", record 1, missing column " & Text.Combine(Missing, ", ") & ". Add the named headers."),
            Numbered = Table.AddIndexColumn(Columns, "Record", 2, 1),
            WithLocation = Table.AddColumn(Numbered, "Location", each
                if [location id] = null or Text.Trim([location id]) = "" then
                    CellError(path, _, "Location ID", "Enter the store ID as text.")
                else [location id], type text),
            WithDate = Table.AddColumn(WithLocation, "Business Date", each
                let
                    DateText = Text.Trim([date]),
                    Dates = List.Transform({"yyyy-MM-dd", "yyyy/M/d", "M/d/yyyy"}, (pattern) =>
                        try Date.FromText(DateText, [Format = pattern, Culture = "en-US"]) otherwise null),
                    Parsed = List.First(List.RemoveNulls(Dates), null)
                in
                    if Parsed = null then CellError(path, _, "Date", "Use YYYY-MM-DD or M/D/YYYY.")
                    else Date.ToText(Parsed, [Format = "yyyy-MM-dd", Culture = "en-CA"]), type text),
            Groups = Table.Group(WithDate, Keys, {{"Records", each [Record]}}),
            Duplicates = Table.SelectRows(Groups, each List.Count([Records]) > 1)
        in
            if Table.IsEmpty(Duplicates) then WithDate
            else CellError(path, [Record = List.Max(Duplicates{0}[Records])], "Date",
                "Keep one row per store and business date."),
    Pos = ReadDaily(PosPath, "net sales"),
    Ledger = ReadDaily(LedgerPath, "status"),
    MissingLedger = Table.NestedJoin(Pos, Keys, Ledger, Keys, "Ledger", JoinKind.LeftAnti),
    CheckedLedger = if Table.IsEmpty(MissingLedger) then Ledger
        else CellError(PosPath, MissingLedger{0}, "Date", "Add the matching store and date to the ledger."),
    Joined = Table.NestedJoin(CheckedLedger, Keys, Pos, Keys, "POS", JoinKind.LeftOuter),
    WithTradingDay = Table.AddColumn(Joined, "Trading Day", each
        let Status = Text.Lower(Text.Trim([status]), "en-CA") in
            if Status = "open" then "1"
            else if Status = "closed" then "0"
            else CellError(LedgerPath, _, "Status", "Use Open or Closed."), type text),
    WithSales = Table.AddColumn(WithTradingDay, "Net Sales (CAD)", each
        if not Table.IsEmpty([POS]) then [POS]{0}[net sales]
        else if [Trading Day] = "0" then "0.00"
        else CellError(LedgerPath, _, "Date", "Recover the POS sales for this open day."), type text),
    Ready = Table.SelectColumns(WithSales, {"Business Date", "Location", "Net Sales (CAD)", "Trading Day"})
in
    Ready
```

The query joins on store ID and business date. A closed date absent from the POS export gets zero sales. A missing open day stops the query.

Sales stay as text in the exported CSV, so quoted amounts keep their commas. Use a dot for decimals. If a query error gives a record number, look in the CSV named in the message. Count the header as the first row and skip blank rows.

With the samples, the February closure for `NL-017` produces `2025-02-03,NL-017,0.00,0`. Run the existing budget command from the checkout with the saved file and the bundled opening plan.

```sh
python3 -m data_report.pos_budget pos-ready.csv --location-plan examples/multi-location-plan.csv
```

```text
Split CAD 1,875,000 across 12 months for 2 stores using sales per open day.
Open output/location-budget.csv.
Open output/location-budget-annual.csv.
```
