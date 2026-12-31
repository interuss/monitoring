# USSLogSet KML

The [`make_kml.py`](./make_kml.py) script merges one or more ASTM F3548-21
`USSLogSet` JSON files (Annex A3 format, e.g. exported by different USSs) into a
single KML file showing the 4D volumes of operational intents and constraints
along the KML timeline.

## Local invocation via `uv`

From the root of the `monitoring` repository:

```shell
PYTHONPATH=. uv run python monitoring/analysis/usslogset_kml/make_kml.py \
  --usslogset /path/to/uss1_usslogset.json \
  --usslogset /path/to/uss2_usslogset.json \
  --output /path/to/output.kml
```

## Invocation via Docker

Set `LOG_PATH` to the folder containing the USSLogSet files:

```shell
export LOG_PATH=/path/to/usslogsets
```

Then run the tool, writing to `output.kml` in that folder:

```shell
docker container run \
  -u "$(id -u):$(id -g)" \
  -v "$LOG_PATH:/logs" \
  interuss/monitoring \
  uv run /app/monitoring/analysis/usslogset_kml/make_kml.py \
      --usslogset /logs/uss1_usslogset.json \
      --usslogset /logs/uss2_usslogset.json \
      --output /logs/output.kml
```
