"""Tests for the column summary helper."""

import unittest

import polars as pl
from polars.testing import assert_frame_equal

from polars_helper_functions import describe_long


class DescribeLongTests(unittest.TestCase):
    def test_eager_and_lazy_mixed_columns(self):
        data = pl.DataFrame(
            {
                "code": [1, None, 1],
                "^code$": [9, 6, 7],
                "*": ["a", "b", "a"],
                "0_n": pl.Series(["a", "a", None], dtype=pl.Categorical),
                "enum": pl.Series(["a", "b", None], dtype=pl.Enum(["a", "b"])),
                "decimal": pl.Series(["1.1", None, "2.2"]).cast(pl.Decimal(10, 2)),
                "flag": [True, None, False],
            }
        )

        result = describe_long(data)

        assert_frame_equal(result, describe_long(data.lazy()))
        self.assertEqual(result["column"].to_list(), data.columns)
        self.assertEqual(result["dtype"].to_list(), [str(dt) for dt in data.dtypes])
        self.assertEqual(result["n_nonmissing"].to_list(), [2, 3, 3, 2, 2, 2, 2])
        self.assertEqual(result["n_missing"].to_list(), [1, 0, 0, 1, 1, 1, 1])
        self.assertEqual(result["min"].to_list(), [1.0, 6.0, None, None, None, 1.1, None])
        self.assertEqual(result["max"].to_list(), [1.0, 9.0, None, None, None, 2.2, None])
        self.assertEqual(result["approx_n_unique"].to_list(), [2, 3, 2, 2, 3, 3, None])

    def test_empty_inputs_keep_the_output_schema(self):
        data = pl.DataFrame(schema={"amount": pl.Float64, "label": pl.Utf8})
        result = describe_long(data.lazy())
        self.assertEqual(result.rows(), [
            ("amount", str(pl.Float64), 0, 0, None, None, 0),
            ("label", str(pl.Utf8), 0, 0, None, None, 0),
        ])

        empty = describe_long(pl.DataFrame().lazy())
        self.assertEqual(empty.shape, (0, 7))
        self.assertEqual(empty.schema, result.schema)

    def test_missing_counts_only_nulls(self):
        data = pl.DataFrame({"amount": [float("nan"), None], "all_null": [None, None]})

        result = describe_long(data)

        self.assertEqual(result.columns[2:4], ["n_nonmissing", "n_missing"])
        self.assertEqual(
            result.select("n_nonmissing", "n_missing").rows(), [(1, 1), (0, 2)]
        )
