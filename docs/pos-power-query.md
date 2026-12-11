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

## Build a month-close table

Use the [January POS actuals](../examples/month-close-actuals.csv), [store roster](../examples/month-close-stores.csv), and [approved monthly budget](../examples/location-budget-original.csv). These are synthetic files. The POS export contains daily net sales before tax in CAD and order counts. Use one daily total per store and date. Include rows with zero sales where appropriate. Keep one name per store ID in the roster.

Run this from the checkout to make the monthly revision for the two sample stores. This locks the January 2027 budgets and revises February through December.

```sh
python3 -m data_report.pos_budget examples/multi-location-pos.csv --location-plan examples/multi-location-plan.csv --closed-months examples/closed-months.csv --annual-targets examples/annual-targets.csv --output output/month-close-revised.csv
```

In Power Query, create a **Blank Query** and open **Advanced Editor**. Paste the query below and set the four paths to the files on your machine. Set `CloseMonth` to the first day of the month you are closing. Select **Close & Load** to put the table in your workbook. Next month, replace the files, update `CloseMonth`, and select **Data > Refresh All**.

Use the monthly revision CSV as `RevisedPath`. The annual CSV is for a separate check. For a December close, the approved CSV must contain rows for both December and next January. You can append the next year's approval rows under the same header.

```powerquery
let
    ActualPath = "/path/to/examples/month-close-actuals.csv",
    RosterPath = "/path/to/examples/month-close-stores.csv",
    ApprovedPath = "/path/to/examples/location-budget-original.csv",
    RevisedPath = "/path/to/output/month-close-revised.csv",
    CloseMonth = #date(2027, 1, 1),
    Period = Date.ToText(CloseMonth, [Format = "yyyy-MM", Culture = "en-CA"]),
    Following = Date.ToText(Date.AddMonths(CloseMonth, 1), [Format = "yyyy-MM", Culture = "en-CA"]),
    Key = {"Store ID"},
    HeaderName = (name as text) as text =>
        let Clean = Text.Lower(Text.Trim(Text.TrimStart(name, Character.FromNumber(65279))), "en-CA") in
            Text.Combine(List.Select(Text.SplitAny(Clean, " #(tab)"), each _ <> ""), " "),
    CellError = (path as text, row as number, column as text, fix as text) =>
        error (path & ", record " & Text.From(row) & ", column " & column & ". " & fix),
    Read = (path as text, idColumn as text, fields as list) as table =>
        let
            Raw = Csv.Document(File.Contents(path), [Delimiter = ",", Encoding = 65001]),
            Nonblank = Table.SelectRows(Raw, each List.AnyTrue(List.Transform(
                Record.FieldValues(_), (value) => value <> null and Text.Trim(value) <> ""
            ))),
            Headers = Table.TransformColumnNames(Table.PromoteHeaders(Nonblank), HeaderName),
            Names = {idColumn} & fields,
            Missing = List.Difference(Names, Table.ColumnNames(Headers)),
            Columns = if List.IsEmpty(Missing) then Table.SelectColumns(Headers, Names)
                else CellError(path, 1, Text.Combine(Missing, ", "), "Add the named headers."),
            Numbered = Table.AddIndexColumn(Columns, "Record", 2, 1)
        in
            Table.AddColumn(Numbered, "Store ID", each
                let Store = Record.Field(_, idColumn) in
                    if Store = null or Text.Trim(Store) = "" then
                        CellError(path, [Record], idColumn, "Enter the store ID as text.")
                    else Text.Trim(Store), type text),
    Money = (value as nullable text, path as text, row as number, column as text) as number =>
        let Amount = try Currency.From(value, "en-US") otherwise null in
            if Amount = null then CellError(path, row, column, "Use a number with a dot for decimals.")
            else Amount,
    DateValue = (value as nullable text, row as number) as date =>
        let
            Formats = {"yyyy-MM-dd", "yyyy/M/d", "M/d/yyyy"},
            Dates = List.Transform(Formats, (pattern) =>
                try Date.FromText(Text.Trim(value), [Format = pattern, Culture = "en-US"]) otherwise null),
            Parsed = List.First(List.RemoveNulls(Dates), null)
        in
            if Parsed = null then CellError(ActualPath, row, "Date", "Use YYYY-MM-DD or M/D/YYYY.")
            else Parsed,
    CheckUnique = (rows as table, keys as list, path as text, column as text) as table =>
        let
            Groups = Table.Group(rows, keys, {{"Records", each [Record]}}),
            Duplicates = Table.SelectRows(Groups, each List.Count([Records]) > 1)
        in
            if Table.IsEmpty(Duplicates) then rows
            else CellError(path, List.Max(Duplicates{0}[Records]), column, "Keep one row per key."),
    Budget = (path as text, month as text, label as text) as table =>
        let
            Raw = Read(path, "store id", {"budget month", "store budget (cad)"}),
            ForMonth = Table.SelectRows(Raw, each Text.Trim([budget month]) = month),
            Checked = CheckUnique(ForMonth, Key, path, "Budget month"),
            WithAmount = Table.AddColumn(Checked, label, each
                Money([#"store budget (cad)"], path, [Record], "Store budget (CAD)"), Currency.Type)
        in
            Table.SelectColumns(WithAmount, Key & {label}),
    Attach = (report as table, lookup as table, label as text, path as text, period as text) as table =>
        let
            Joined = Table.NestedJoin(report, Key, lookup, Key, "Match", JoinKind.LeftOuter),
            Attached = Table.AddColumn(Joined, label, each
                if Table.RowCount([Match]) = 1 then Record.Field([Match]{0}, label)
                else error (path & ", Store ID " & [Store ID] & ", " & period &
                    ". Check that the file has one matching " & label & " value for this store."))
        in
            Table.RemoveColumns(Attached, {"Match"}),
    Actual = Read(ActualPath, "location id", {"date", "net sales"}),
    ByDate = Table.AddColumn(Actual, "Business Date", each DateValue([date], [Record]), type date),
    Current = Table.SelectRows(ByDate, each Date.StartOfMonth([Business Date]) = CloseMonth),
    Daily = CheckUnique(Current, Key & {"Business Date"}, ActualPath, "Date"),
    DailySales = Table.AddColumn(Daily, "Daily sales", each
        Money([net sales], ActualPath, [Record], "Net Sales"), Currency.Type),
    ActualByStore = Table.Group(DailySales, Key, {{"Actual (CAD)",
        each List.Sum([Daily sales], Precision.Decimal), Currency.Type}}),
    Roster = Table.RenameColumns(Read(RosterPath, "store id", {"store name"}), {{"store name", "Store name"}}),
    Approved = Budget(ApprovedPath, Period, "Approved (CAD)"),
    MissingApproval = Table.NestedJoin(ActualByStore, Key, Approved, Key, "Match", JoinKind.LeftAnti),
    CheckedApproval = if Table.IsEmpty(MissingApproval) and not Table.IsEmpty(Approved) then Approved else
        error (ApprovedPath & ", column Budget month. Check the approved rows for each store in " & Period & "."),
    Names = Attach(CheckedApproval, Roster, "Store name", RosterPath, Period),
    WithActual = Attach(Names, ActualByStore, "Actual (CAD)", ActualPath, Period),
    WithGap = Table.AddColumn(WithActual, "Actual minus approved (CAD)", each
        Value.Subtract([#"Actual (CAD)"], [#"Approved (CAD)"], Precision.Decimal), Currency.Type),
    NextApproved = Attach(WithGap, Budget(ApprovedPath, Following, "Next month approved (CAD)"),
        "Next month approved (CAD)", ApprovedPath, Following),
    NextRevised = Attach(NextApproved, Budget(RevisedPath, Following, "Next month revised (CAD)"),
        "Next month revised (CAD)", RevisedPath, Following),
    Columns = {"Store ID", "Store name", "Actual (CAD)", "Approved (CAD)", "Actual minus approved (CAD)",
        "Next month approved (CAD)", "Next month revised (CAD)"},
    Ordered = Table.SelectColumns(NextRevised, Columns),
    Typed = Table.TransformColumnTypes(Ordered, {{"Store name", type text}, {"Actual (CAD)", Currency.Type},
        {"Next month approved (CAD)", Currency.Type}, {"Next month revised (CAD)", Currency.Type}})
in
    Table.Sort(Typed, {{"Store ID", Order.Ascending}})
```

The approved close month determines the stores in the table. Check any missing rows before refreshing again. A zero-sales store needs an explicit zero in the POS export. Load `Store ID` as text to preserve any leading zeroes.

The sample closes January 2027 and shows the February 2027 budgets. Sales and budgets are in CAD. A negative difference means sales came in below budget.

| Store ID | Store name | Actual (CAD) | Approved (CAD) | Actual minus approved (CAD) | Next month approved (CAD) | Next month revised (CAD) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| NL-017 | Sample Store A | 84,251.03 | 85,047 | -795.97 | 66,320 | 45,250 |
| NL-042 | Sample Store B | 59,604.68 | 58,747 | 857.68 | 50,363 | 50,363 |
