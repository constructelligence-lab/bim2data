# Contributing

Issues and pull requests are welcome. Most useful: IFC classes to map, QC checks you rely on, price-book
and IDS edge cases, and sample files that break it (strip anything confidential first).

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[test]"
pytest
python examples/make_samples.py   # rebuild the example files
```

Keep quantities in SI units, say how any derived value was computed, and add a test with each change.

## Diagrams

The README diagrams are generated: `python docs/make_diagrams.py` writes `docs/*-light.svg` and `*-dark.svg`.
