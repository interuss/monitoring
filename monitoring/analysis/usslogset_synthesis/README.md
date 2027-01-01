# USSLogSet position synthesis

synthesize_positions generates a USSLogSet with synthetic positions reports
according to a synthesis configuration.

## Example invocation

From the repository root:

```sh
uv run python -m monitoring.analysis.usslogset_synthesis.synthesize_positions \
  --config file://monitoring/analysis/usslogset_synthesis/default.json \
  --usslogset monitoring/uss_qualifier/test_data/usa/sf/usslogset.json \
  --output /tmp/sf-with-positions.json
```

## Behavior

The tool uses the last observed volume definition for each operational intent,
including planned intents. It uses the time bounds of that definition as the
simulated flight window. The nominal path connects the centers of successive
4D overlaps with straight segments and uses the first and last volume centers
as endpoints. The tool warns and skips an intent when its volumes cannot support
that construction. It preserves existing USSLogSet records and skips intents
that already have entries with reports in `operational_intent_positions`.

Control error is time-correlated and gusts are smooth pulses with random
directions. The tool adds independent measurement noise to the resulting true
positions when writing the reports.
