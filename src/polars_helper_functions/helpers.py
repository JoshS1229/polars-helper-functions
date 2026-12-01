"""Helper functions for working with Polars."""

from __future__ import annotations

import time
from collections.abc import Iterable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import polars as pl


def timer_start(description: str | None = None) -> tuple[float, str | None]:
    """Start a timer and optionally record what is being timed.

    Pass the returned value directly to :func:`timer_end`.

    Examples
    --------
    >>> start = timer_start("Merge FMIS")
    >>> # ... merge data ...
    >>> elapsed = timer_end(start)  # doctest: +SKIP
    Merged FMIS Elapsed Time: 12.43 seconds
    """
    if description is not None and not isinstance(description, str):
        raise TypeError("`description` must be a string or None.")

    return time.perf_counter(), description


def timer_end(start: tuple[float, str | None]) -> float:
    """Stop a timer, print its elapsed time, and return the seconds elapsed.

    Durations under a minute are displayed in seconds. Longer durations are
    displayed as minutes and seconds. A description's first word is changed
    from a simple command ending (for example, ``Merge``) to a completed one
    (``Merged``).

    Examples
    --------
    >>> start = timer_start()
    >>> elapsed = timer_end(start)  # doctest: +SKIP
    Elapsed Time: 12.43 seconds
    >>> start = timer_start("Merge FMIS")
    >>> elapsed = timer_end(start)  # doctest: +SKIP
    Merged FMIS Elapsed Time: 1 minute 5.43 seconds
    """
    started_at, description = start
    elapsed = time.perf_counter() - started_at

    if elapsed < 60:
        duration = f"{elapsed:.2f} seconds"
    else:
        minutes, seconds = divmod(elapsed, 60)
        unit = "minute" if int(minutes) == 1 else "minutes"
        duration = f"{int(minutes)} {unit} {seconds:.2f} seconds"

    prefix = ""
    if description:
        first_word, separator, remainder = description.partition(" ")
        completed_word = first_word + ("d" if first_word.endswith("e") else "ed")
        prefix = f"{completed_word}{separator}{remainder} "

    print(f"{prefix}Elapsed Time: {duration}")
    return elapsed


def order(
    df: pl.DataFrame | pl.LazyFrame,
    *columns: str | Iterable[str] | pl.Expr,
    before: str | None = None,
    after: str | None = None,
) -> pl.DataFrame | pl.LazyFrame:
    """Reorder columns while retaining all unspecified columns.

    Column names, iterables of names, and Polars selectors are supported.
    Requested columns move to the front by default, or immediately before or
    after an anchor. Duplicate requests use their first requested position.

    Examples
    --------
    >>> import polars as pl
    >>> import polars.selectors as cs
    >>> df = pl.DataFrame({"a": [1], "b": [2], "c": [3], "d": [4]})
    >>> order(df, "b", "a").columns
    ['b', 'a', 'c', 'd']
    >>> order(df, ["c", "a"], after="b").columns
    ['b', 'c', 'a', 'd']
    >>> order(df, cs.numeric()).columns
    ['a', 'b', 'c', 'd']
    """
    import polars as pl
    import polars.selectors as cs

    if not isinstance(df, (pl.DataFrame, pl.LazyFrame)):
        raise TypeError("`df` must be a polars.DataFrame or polars.LazyFrame.")
    if before is not None and after is not None:
        raise ValueError("Only one of `before` or `after` may be supplied.")

    available = (
        df.columns if isinstance(df, pl.DataFrame) else df.collect_schema().names()
    )
    available_set = set(available)
    requested: list[str] = []
    seen: set[str] = set()

    def add(spec: object) -> None:
        if isinstance(spec, str):
            names = (spec,)
        elif cs.is_selector(spec):
            names = cs.expand_selector(df, spec)
        elif isinstance(spec, Iterable):
            for item in spec:
                if not isinstance(item, str):
                    raise TypeError(
                        "Column iterables passed to `order` must contain only strings."
                    )
                add(item)
            return
        else:
            raise TypeError(
                "Column specifications must be names, iterables of names, "
                "or Polars selectors."
            )

        for name in names:
            if name not in available_set:
                raise ValueError(f"Column not found in input: {name}")
            if name not in seen:
                requested.append(name)
                seen.add(name)

    for specification in columns:
        add(specification)

    anchor = before if before is not None else after
    if anchor is not None:
        if not isinstance(anchor, str):
            raise TypeError("`before` and `after` must be column names.")
        if anchor not in available_set:
            raise ValueError(f"Anchor column not found in input: {anchor}")
        if anchor in seen:
            raise ValueError("The anchor column cannot also be reordered.")

    remaining = [name for name in available if name not in seen]
    if anchor is None:
        ordered = requested + remaining
    else:
        position = remaining.index(anchor) + (after is not None)
        ordered = remaining[:position] + requested + remaining[position:]

    return df.select(ordered)


def trim_memory():
    """Trim unused pages from the current process's Windows working set.

    This helper is intended for occasional use after a memory-intensive
    operation whose final result is much smaller than its intermediate data.
    On non-Windows platforms it is a no-op.

    Raises
    ------
    OSError
        If Windows cannot empty the current process's working set.
    """
    import ctypes
    import gc
    import os
    from ctypes import wintypes

    if os.name != "nt":
        return

    # Release unreachable Python objects before asking Windows to reclaim
    # unused physical-memory pages from the process working set.
    gc.collect()

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)

    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.EmptyWorkingSet.argtypes = [wintypes.HANDLE]
    psapi.EmptyWorkingSet.restype = wintypes.BOOL

    process = kernel32.GetCurrentProcess()
    if not psapi.EmptyWorkingSet(process):
        error = ctypes.get_last_error()
        raise OSError(error, ctypes.FormatError(error))


def sample_lazyframe(
    lf,
    n_rows: int,
    seed: int = 0,
):
    """
    Return a deterministic pseudo-random sample from a Polars LazyFrame.

    The function uses a fast *systematic sampling* strategy on a temporary
    row index to avoid collecting the full dataset before sampling:

    1) lazily compute total row count
    2) derive a stride so at least `n_rows` candidates are selected
    3) choose a seed-based starting offset for reproducibility
    4) filter rows where `row_index % stride == offset`
    5) materialize only the requested sample size

    Parameters
    ----------
    lf : polars.LazyFrame
        Input LazyFrame to sample from.
    n_rows : int
        Number of rows to return in the sampled output.
    seed : int, default 0
        Seed used to select the deterministic starting offset.

    Returns
    -------
    polars.DataFrame
        Sampled DataFrame with up to `n_rows` rows (exactly `n_rows` when
        available).

    Examples
    --------
    >>> import polars as pl
    >>> lf_base = pl.scan_parquet("data/base.parquet")
    >>> lf_base_sample = sample_lazyframe(lf_base, n_rows=1_000, seed=42)
    >>> lf_base_sample.shape
    (1000, lf_base.collect_schema().len())
    """
    import polars as pl

    if not isinstance(lf, pl.LazyFrame):
        raise TypeError("`lf` must be a polars.LazyFrame.")
    if n_rows <= 0:
        raise ValueError("`n_rows` must be a positive integer.")

    total_rows = lf.select(pl.len().alias("_n")).collect().item()
    if total_rows <= n_rows:
        return lf.collect()

    # Systematic sample with a deterministic offset:
    # fast (no full in-memory collect) and reasonably representative across
    # the full scan order while still being reproducible with `seed`.
    stride = max(total_rows // n_rows, 1)
    offset = seed % stride

    return (
        lf.with_row_index("__row_index")
        .filter((pl.col("__row_index") % stride) == offset)
        .drop("__row_index")
        .limit(n_rows)
        .collect()
    )


def save_schema(schema_or_frame, schema_path, infer_schema_length=None):
    """
    Save a Polars schema as JSON using dtype string representations.

    Parameters
    ----------
    schema_or_frame : Mapping[str, polars.DataType] | polars.Schema | polars.DataFrame | polars.LazyFrame
        Schema-like object to persist. This can be:
        - output of `collect_schema()`
        - a schema mapping
        - a `DataFrame`
        - a `LazyFrame`
    schema_path : str | pathlib.Path
        JSON destination path.
    infer_schema_length : int | None, default None
        Included for API compatibility with schema-inference workflows.
        This parameter is currently not used when the input is already a
        DataFrame/LazyFrame/schema object.
    """
    import json
    from pathlib import Path

    import polars as pl

    if isinstance(schema_or_frame, pl.LazyFrame):
        schema = schema_or_frame.collect_schema()
    elif isinstance(schema_or_frame, pl.DataFrame):
        schema = schema_or_frame.schema
    elif hasattr(schema_or_frame, "items"):
        schema = schema_or_frame
    else:
        raise TypeError(
            "`schema_or_frame` must be a Polars DataFrame/LazyFrame or a schema-like mapping."
        )

    _ = infer_schema_length  # reserved for compatibility with scan/read workflows

    schema_path = Path(schema_path)
    schema_path.parent.mkdir(parents=True, exist_ok=True)

    schema_to_save = {col: repr(dtype) for col, dtype in schema.items()}

    with schema_path.open("w", encoding="utf-8") as f:
        json.dump(schema_to_save, f, indent=2)


def load_saved_schema(schema_path):
    """
    Load a saved schema JSON and return a Polars-compatible schema mapping.

    Parameters
    ----------
    schema_path : str | pathlib.Path
        Path to JSON schema created by `save_schema`.

    Returns
    -------
    dict[str, polars.DataType]
        Schema dictionary that can be passed to `scan_csv(..., schema=...)`
        or `read_csv(..., schema=...)`.
    """
    import json
    from pathlib import Path

    import polars as pl

    schema_path = Path(schema_path)
    with schema_path.open(encoding="utf-8") as f:
        saved_schema = json.load(f)

    namespace = {
        name: getattr(pl, name)
        for name in (
            "Int8",
            "Int16",
            "Int32",
            "Int64",
            "UInt8",
            "UInt16",
            "UInt32",
            "UInt64",
            "Float32",
            "Float64",
            "String",
            "Boolean",
            "Date",
            "Time",
            "Datetime",
            "Duration",
            "Binary",
            "Decimal",
            "Categorical",
            "Enum",
            "Object",
            "Null",
            "Unknown",
            "List",
            "Array",
            "Struct",
        )
    }

    return {
        col: eval(dtype_repr, {"__builtins__": {}}, namespace)
        for col, dtype_repr in saved_schema.items()
    }


def describe_long(data: pl.DataFrame | pl.LazyFrame) -> pl.DataFrame:
    """Return one summary row per input column in its original order.

    `n_nonmissing` counts non-null values and `n_missing` counts nulls.
    Numeric columns have Float64 extrema. Numeric, string, categorical, and
    enum columns have approximate distinct counts, including null as a
    distinct value. Unsupported statistics are returned as nulls.
    """
    import polars as pl

    output_schema = {
        "column": pl.Utf8,
        "dtype": pl.Utf8,
        "n_nonmissing": pl.get_index_type(),
        "n_missing": pl.get_index_type(),
        "min": pl.Float64,
        "max": pl.Float64,
        "approx_n_unique": pl.get_index_type(),
    }
    lf = data.lazy()
    # Polars 0.20 exposes the lazy schema as a property.
    collect_schema = getattr(lf, "collect_schema", None)
    schema = lf.schema if collect_schema is None else collect_schema()
    if not schema:
        return pl.DataFrame(schema=output_schema)

    # Rename by position so wildcard and regex-like column names stay literal.
    aliases = {name: str(i) for i, name in enumerate(schema)}
    lf = lf.select(pl.all().name.map(aliases.__getitem__))
    exprs = []
    for name, dtype in schema.items():
        alias = aliases[name]
        col = pl.col(alias)
        exprs.append(col.count().alias(f"{alias}_n"))
        exprs.append(col.null_count().alias(f"{alias}_missing"))
        numeric = dtype.is_numeric()
        if numeric:
            exprs.append(col.min().cast(pl.Float64).alias(f"{alias}_min"))
            exprs.append(col.max().cast(pl.Float64).alias(f"{alias}_max"))
        if numeric or dtype.base_type() in (pl.Utf8, pl.Categorical, pl.Enum):
            if dtype.base_type() == pl.Decimal:
                # Earlier Polars releases cannot hash Decimal directly.
                col = col.cast(pl.Float64 if collect_schema is None else pl.Utf8)
            exprs.append(col.approx_n_unique().alias(f"{alias}_nu"))

    stats = lf.select(exprs).collect().row(0, named=True)
    rows = [
        (
            name,
            str(dtype),
            stats[f"{i}_n"],
            stats[f"{i}_missing"],
            stats.get(f"{i}_min"),
            stats.get(f"{i}_max"),
            stats.get(f"{i}_nu"),
        )
        for i, (name, dtype) in enumerate(schema.items())
    ]
    return pl.DataFrame(rows, schema=output_schema, orient="row")


def show_unique(lf, cols, mode: str = "column"):
    """
    Show unique values from one or more columns in a Polars LazyFrame.

    Parameters
    ----------
    lf : polars.LazyFrame
        LazyFrame containing the columns.
    cols : str | list[str] | tuple[str, ...]
        One or more columns to inspect.
    mode : {"column", "row"}, default "column"
        - "column": shows unique values separately for each column
        - "row": shows unique row combinations across the selected columns
    """
    import polars as pl

    if not isinstance(cols, (list, tuple)):
        cols = [cols]

    if mode == "row":
        print(lf.select(cols).unique().collect())
    else:
        result = lf.select([pl.col(c).unique().sort().alias(c) for c in cols]).collect()
        print(result)


def tab(df, col):
    """
    Create a one-way or multi-way frequency table with proportions.

    Parameters
    ----------
    df : polars.DataFrame | polars.LazyFrame
        Input frame to tabulate.
    col : str | list[str]
        Grouping column name(s).

    Returns
    -------
    polars.DataFrame | polars.LazyFrame
        Frequency table sorted by the grouping column(s). Returns the same
        frame type as the input.
    """
    import polars as pl

    if not isinstance(df, (pl.DataFrame, pl.LazyFrame)):
        raise TypeError("`df` must be a polars.DataFrame or polars.LazyFrame.")

    group_cols = [col] if isinstance(col, str) else list(col)
    if not group_cols:
        raise ValueError("`col` must contain at least one column name.")

    available_cols = df.columns if isinstance(df, pl.DataFrame) else df.collect_schema().names()
    missing = [c for c in group_cols if c not in available_cols]
    if missing:
        missing_cols = ", ".join(missing)
        raise ValueError(f"Column(s) not found in input: {missing_cols}")

    table = (
        df.group_by(group_cols)
        .agg(pl.len().alias("Frequency"))
        .with_columns((pl.col("Frequency") / pl.col("Frequency").sum()).alias("Proportion"))
        .sort(group_cols)
    )

    if isinstance(df, pl.LazyFrame):
        return table.collect()

    return table


def write_excel_polars(file_path, df, sheet_name, mode: str = "raw", table_name: str | None = None):
    """
    Write a Polars DataFrame to one worksheet in an Excel workbook.

    - If the workbook does not exist, create it
    - If the sheet exists, replace it
    - mode="raw": write plain cells
    - mode="table": write as an Excel table
    - Date/Datetime columns use Excel date/datetime number formats

    Existing workbooks are edited at the OOXML package level: only the target
    worksheet (and its table metadata, when requested) is replaced, and date
    number formats are added to the shared styles as needed. Other
    sheets, formulas, array formulas, pivot caches, and unsupported Excel
    extensions are copied without being interpreted or rewritten by openpyxl.
    """
    from pathlib import Path

    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.table import Table

    from ._xlsx import _temporal_formats, update_xlsx_sheet

    file_path = Path(file_path)

    if mode not in {"raw", "table"}:
        raise ValueError("`mode` must be either 'raw' or 'table'.")

    column_formats = _temporal_formats(df)

    if file_path.exists():
        update_xlsx_sheet(file_path, df, sheet_name, mode, table_name)
        return

    # openpyxl is retained only for creating a brand-new workbook, where there
    # cannot yet be any pivot tables or formulas to preserve.
    wb = Workbook()
    if "Sheet" in wb.sheetnames:
        wb.remove(wb["Sheet"])

    ws = wb.create_sheet(sheet_name)
    ws.append(df.columns)

    for row in df.iter_rows():
        ws.append(row)

    for column, number_format in column_formats.items():
        for row in range(2, df.height + 2):
            ws.cell(row, column).number_format = number_format

    if mode == "table":
        if table_name is None:
            table_name = f"tbl_{sheet_name.replace(' ', '_')}"

        nrows = df.height + 1
        ncols = df.width
        end_col = get_column_letter(ncols)
        table_ref = f"A1:{end_col}{nrows}"

        tab = Table(displayName=table_name, ref=table_ref)
        ws.add_table(tab)

    wb.save(file_path)


def clean_names(obj):
    """
    Clean column names into snake_case format.

    Parameters
    ----------
    obj : list[str], polars.DataFrame, or polars.LazyFrame
        Either:
        - a list of column names to clean, or
        - a Polars DataFrame/LazyFrame whose columns should be cleaned

    Returns
    -------
    list[str] or polars.DataFrame or polars.LazyFrame
        - If input is a list: returns cleaned list of column names
        - If input is a DataFrame/LazyFrame: returns object with renamed columns
    """
    import re

    import polars as pl

    def _clean(col):
        col = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", col)
        col = re.sub(r"([A-Z])([A-Z][a-z])", r"\1_\2", col)
        col = col.lower()
        col = re.sub(r"[\s\-\/\.]+", "_", col)
        col = re.sub(r"[^a-z0-9_]", "", col)
        col = re.sub(r"_+", "_", col)
        col = col.strip("_")
        return col

    if isinstance(obj, list):
        return [_clean(c) for c in obj]

    if isinstance(obj, (pl.DataFrame, pl.LazyFrame)):
        mapping = {c: _clean(c) for c in obj.columns}
        return obj.rename(mapping)

    raise TypeError("Input must be list[str], polars.DataFrame, or polars.LazyFrame.")


def clean_strings(df, cols=None, normalize: bool = False):
    """
    Clean string columns in a Polars DataFrame or LazyFrame.

    Default behavior:
    - strip leading/trailing whitespace
    - normalize unicode (NFKC)
    - remove control characters
    - collapse repeated whitespace

    Optional normalize=True:
    - convert to lowercase
    - remove all whitespace
    - remove punctuation
    - designed to make similar strings identical
    """
    import polars as pl
    import polars.selectors as cs

    if cols is None:
        expr = cs.string()
    elif isinstance(cols, str):
        expr = pl.col(cols)
    elif isinstance(cols, (list, tuple)):
        expr = pl.col(list(cols))
    else:
        expr = cols

    expr = (
        expr
        .str.normalize("NFKC")
        .str.replace_all(r"[\x00-\x1F\x7F]", "")
        .str.replace_all(r"\s+", " ")
        .str.strip_chars()
    )

    if normalize:
        expr = (
            expr
            .str.to_lowercase()
            .str.replace_all(r"\s+", "")
            .str.replace_all(r"[^\w]", "")
        )

    return df.with_columns(expr)


def check_merge(left, right, on=None, left_on=None, right_on=None):
    """
    Print a Stata-like merge summary for two Polars DataFrames or LazyFrames.

    The merge summary is always printed to the console. Unmatched unique merge
    keys are printed below the summary and returned as a Polars DataFrame so
    they can be inspected in full by assigning the function call to a variable.

    Notes
    -----
    This checks unique merge keys, not raw row counts.
    """
    import polars as pl

    if on is None and (left_on is None or right_on is None):
        raise ValueError("Provide either `on` or both `left_on` and `right_on`.")

    if on is not None:
        left_keys = [on] if isinstance(on, str) else list(on)
        right_keys = left_keys
        output_keys = left_keys
    else:
        left_keys = [left_on] if isinstance(left_on, str) else list(left_on)
        right_keys = [right_on] if isinstance(right_on, str) else list(right_on)
        output_keys = left_keys

    left = left.select(left_keys)
    right = right.select(right_keys)

    if hasattr(left, "collect"):
        left = left.collect()
    if hasattr(right, "collect"):
        right = right.collect()

    left_unique = left.unique()
    right_unique = right.unique()

    left_is_unique = left.height == left_unique.height
    right_is_unique = right.height == right_unique.height

    if left_is_unique and right_is_unique:
        merge_type = "1:1"
    elif not left_is_unique and right_is_unique:
        merge_type = "m:1"
    elif left_is_unique and not right_is_unique:
        merge_type = "1:m"
    else:
        merge_type = "m:m"

    if on is not None:
        matched = left_unique.join(right_unique, on=left_keys, how="inner").height
        left_only_df = left_unique.join(right_unique, on=left_keys, how="anti")
        right_only_df = right_unique.join(left_unique, on=right_keys, how="anti")
    else:
        matched = left_unique.join(
            right_unique,
            left_on=left_keys,
            right_on=right_keys,
            how="inner",
        ).height

        left_only_df = left_unique.join(
            right_unique,
            left_on=left_keys,
            right_on=right_keys,
            how="anti",
        )

        right_only_df = (
            right_unique.join(
                left_unique,
                left_on=right_keys,
                right_on=left_keys,
                how="anti",
            )
            .rename(dict(zip(right_keys, output_keys)))
            .select(output_keys)
        )

    left_only = left_only_df.height
    right_only = right_only_df.height
    total = matched + left_only + right_only

    print()
    print("Merge result".center(38))
    print("-" * 38)
    print(f"{'Not matched':<24}{left_only + right_only:>14,}")
    print(f"{'    from left only':<24}{left_only:>14,}")
    print(f"{'    from right only':<24}{right_only:>14,}")
    print(f"{'Matched':<24}{matched:>14,}")
    print("-" * 38)
    print(f"{'Total':<24}{total:>14,}")
    print("-" * 38)
    print(f"{'Merge type':<24}{merge_type:>14}")
    print()

    unmatched = pl.concat(
        [
            left_only_df.with_columns(pl.lit("left_only").alias("_merge")),
            right_only_df.with_columns(pl.lit("right_only").alias("_merge")),
        ],
        how="diagonal",
    )

    print("Unmatched merge keys".center(38))
    print("-" * 38)
    print(unmatched)

    return unmatched
