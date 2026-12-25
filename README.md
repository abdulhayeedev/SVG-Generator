# SVG-Generator

Python script that turns a CSV of bearing dimensions into technical-drawing style SVG files, one per part.

## Input

`bearings.csv` in the same folder, with these columns:

| Column | Meaning |
| --- | --- |
| `part_number` | Bearing part number, used for the output file name |
| `type` | Bearing type |
| `id` | Inner diameter |
| `od` | Outer diameter |
| `width` | Width |

## What you get

Each part gets an SVG drawing with a centreline, hatched section and dimension lines for the inner diameter, outer diameter and width. Files are written to `output/`.

The script checks the CSV and the dimensions first (for example that the inner diameter is smaller than the outer diameter). Rows that fail are skipped with a clear message, and a summary of generated and skipped rows is printed at the end.

## Run it

```bash
pip install drawsvg
python generate.py
```
