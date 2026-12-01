# polars-helper-functions

Reusable helper utilities for common Polars workflows, including:

- Showing unique values by column or row combinations
- Summarizing data types, null and non-null counts, ranges, and approximate distinct counts by column
- Writing Polars data to Excel (raw or table mode)
- Cleaning column names into snake_case
- Cleaning/normalizing string columns
- Checking merge quality with a Stata-style merge summary
- Saving/loading Polars schemas to/from JSON for reproducible imports
- Returning unused working-set memory to Windows after large operations
- Reordering columns with Stata-style front, `before`, or `after` placement
- Timing operations with concise, reusable start/end helpers

## Installation

### Option A: Local editable install (best while developing)

From the repository root:

```bash
pip install -e .
```

### Option B: Standard local install

```bash
pip install .
```

## Quick usage

### Import conventions

Use the package namespace (`phf`) for **transformation** helpers, and import
**inspection** helpers directly by function name.

```python
import polars as pl
import polars.selectors as cs
import polars_helper_functions as phf
from polars_helper_functions import check_merge, describe_long, sample_lazyframe, show_unique, tab
```

This keeps call sites clear:

- `phf.clean_names(...)`, `phf.clean_strings(...)`, `phf.save_schema(...)`, etc. for transformations/workflow helpers
- `show_unique(...)`, `describe_long(...)`, `check_merge(...)`, `tab(...)` for inspection/diagnostics

### Example

```python
import polars as pl
import polars_helper_functions as phf
from polars_helper_functions import check_merge, describe_long, show_unique, tab

lf = pl.DataFrame({"Customer ID": [1, 2, 2], "State": ["CA", "CA", "NY"]}).lazy()
show_unique(lf, ["State"])
print(describe_long(lf))

# Clean names
cleaned = phf.clean_names(pl.DataFrame({"Customer ID": [1], "Order-Date": ["2026-01-01"]}))
print(cleaned.columns)  # ['customer_id', 'order_date']

# Clean/normalize strings
cleaned = phf.clean_strings(cleaned)

# Save/load schema directly from LazyFrame/DataFrame/schema
lf = pl.scan_csv("data/*.csv", infer_schema_length=None)
phf.save_schema(lf, "intermediate/schema.json", infer_schema_length=None)
loaded_schema = phf.load_saved_schema("intermediate/schema.json")

# After a memory-intensive operation, ask Windows to release unused pages
phf.trim_memory()

# Deterministic pseudo-random sample from LazyFrame
lf_base = pl.scan_parquet("data/base.parquet")
lf_base_sample = phf.sample_lazyframe(lf_base, n_rows=1_000, seed=42)

# Frequency tables are inspection helpers
df = pl.DataFrame({"state": ["CA", "CA", "NY"], "segment": ["A", "B", "A"]})
print(tab(df, ["state", "segment"]))

# Move named columns (or selector matches) without dropping other columns
ordered = phf.order(df, "segment", cs.starts_with("state"))
ordered = phf.order(df, "segment", after="state")

# Time an operation; timer_end also returns the elapsed seconds
start = phf.timer_start("Merge FMIS")
# ... merge data ...
elapsed_seconds = phf.timer_end(start)

# Descriptions are optional
start = phf.timer_start()
# ... do work ...
elapsed_seconds = phf.timer_end(start)
```

## API

### `show_unique(lf, cols, mode="column")`
Show unique values from one or more columns in a `LazyFrame`.

### `describe_long(data)`

Return one row per column of a `DataFrame` or `LazyFrame` in input order.
The summary includes `column`, `dtype`, `n_nonmissing`, `n_missing`, `min`, `max`,
and `approx_n_unique`. `n_missing` counts nulls. `n_nonmissing` counts all
non-null values, including floating-point NaN values. The Float64 extrema
apply to numeric columns. Approximate distinct counts apply to numeric,
string, categorical, and enum columns and count null
as a distinct value. Unsupported statistics are null. On Polars 0.20, Decimal
distinct counts use Float64 conversion, which can merge very close values.

### `tab(df, col)`
Create one-way or multi-way frequency tables with proportions.

### `write_excel_polars(file_path, df, sheet_name, mode="raw", table_name=None)`

Writes or replaces a single worksheet. For an existing `.xlsx` file, the
function edits the worksheet's OOXML part directly instead of loading and
saving the workbook through openpyxl. This leaves unrelated formulas, array
formulas, pivot caches, and Excel extension data untouched. `mode="table"`
writes the output as an Excel table; `mode="raw"` writes ordinary cells.

Polars `Date` columns display as `yyyy-mm-dd`, and `Datetime` columns display
as `yyyy-mm-dd hh:mm:ss`, in both modes and when creating, adding, or replacing
sheets. Values remain Excel date/datetime cells, including the time component;
typed null cells receive the same column format. String columns are not inferred
as dates. Existing style definitions retain their indices when date formats are
added. Excel cannot represent time zones: convert timezone-aware columns to the
desired zone, then use `.dt.replace_time_zone(None)` before exporting.

On Windows and network shares, replacement is retried up to six times over
3.1 seconds if access is temporarily denied. Keep the workbook closed in Excel
while writing. If access remains denied, the function raises `PermissionError`
with guidance and leaves the existing workbook unchanged; earlier successful
sheet writes remain saved. Sheet names beginning with `N` need no special handling.

### `clean_names(obj)`
Clean column names into snake_case for a list of names or a DataFrame/LazyFrame.

### `clean_strings(df, cols=None, normalize=False)`
Standardize string columns with optional aggressive normalization.

### `check_merge(left, right, on=None, left_on=None, right_on=None)`
Print merge diagnostics based on unique keys, print unmatched keys below the merge result,
and return the unmatched keys as a Polars DataFrame for full inspection when assigned to a
variable.

### `sample_lazyframe(lf, n_rows, seed=0)`
Return a deterministic pseudo-random sample from a `LazyFrame` as a `DataFrame`.

### `save_schema(schema_or_frame, schema_path, infer_schema_length=None)`
Save a schema, DataFrame, or LazyFrame to a JSON schema file.

### `load_saved_schema(schema_path)`
Load a schema JSON file and return a `dict[str, pl.DataType]` usable in Polars `schema=`.

### `trim_memory()`
Run Python garbage collection and ask Windows to remove unused physical-memory pages
from the current process's working set. This function is a no-op on other operating
systems and is intended for occasional use after memory-intensive operations.

### `order(df, *columns, before=None, after=None)`
Move named columns or columns matched by Polars selectors to the front, or place
them immediately before/after an anchor. Iterables of column names are accepted;
unspecified columns retain their relative order. Arbitrary computed expressions
are intentionally not supported because this helper only reorders existing columns.

### `timer_start(description=None)` / `timer_end(start)`
Start a timer using `time.perf_counter()`, then print the elapsed time in seconds or
minutes/seconds. Pass the value returned by `timer_start()` to `timer_end()`; no global
state is used. `timer_end()` also returns the elapsed number of seconds as a float.

## Development notes

- Source code uses `src/` layout.
- Packaging metadata is in `pyproject.toml`.

## License

MIT
