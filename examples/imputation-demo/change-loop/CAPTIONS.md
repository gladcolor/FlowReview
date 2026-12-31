# Captions written by a real assistant

The task "Say what each step does" was given to Codex (codex-cli 0.174 alpha, `codex exec
--sandbox workspace-write`, started in the review store so that it could read the project and
not write to it) on 2026-12-11, on a fresh copy of this demo's project. It ran for 72 seconds
and used about 29,400 tokens.

Afterwards the copy of the project was identical to the original, and `captions.json` in its
review store held 20 captions, all signed `ai:codex`. Steps that already had a docstring or a
comment were left alone, and plain returns were skipped, as the task asks. These are the lines,
unedited, beside the code each is about:

| Where | Code | What Codex says it does |
|---|---|---|
| `analysis/impute.py:26` | `medians = {}` | Start a collection of replacement medians for missing measurements. |
| `analysis/impute.py:27` | `for column in columns` | Calculate each measurement column's replacement median from training data. |
| `analysis/io.py:12` | `rows = []` | Start a collection for the parsed measurement rows. |
| `analysis/io.py:13` | `with open(path, newline='', encoding='utf-8') as f` | Open the measurement CSV for reading as UTF-8 text. |
| `analysis/io.py:14` | `for raw in csv.DictReader(f)` | Read each measurement using column headers to identify its fields. |
| `analysis/io.py:15` | `row = {"id": int(raw["id"]), "group": raw["group"]}` | Preserve each measurement's numeric identifier and treatment group. |
| `analysis/io.py:16` | `for column in VALUE_COLUMNS` | Process the dose and response fields as numeric measurements. |
| `analysis/io.py:17` | `text = raw[column].strip()` | Remove surrounding whitespace before checking whether the measurement is missing. |
| `analysis/io.py:18` | `row[column] = float(text) if text else None` | Convert measurements to numbers, marking blank cells as missing. |
| `analysis/io.py:19` | `rows.append(row)` | Collect the parsed measurement for splitting and analysis. |
| `analysis/io.py:33` | `os.makedirs(out_dir, exist_ok=True)` | Ensure the output folder exists before saving the analysis products. |
| `analysis/io.py:36` | `with open(os.path.join(out_dir, 'medians.json'), 'w', encoding='… as…` | Open medians.json to replace any previously saved imputation medians. |
| `analysis/io.py:37` | `json.dump(medians, f, indent=1, sort_keys=True)` | Save imputation medians as readable JSON with consistently ordered keys. |
| `analysis/io.py:38` | `with open(os.path.join(out_dir, 'report.json'), 'w', encoding='u… as…` | Open report.json to replace any previously saved analysis report. |
| `analysis/io.py:39` | `json.dump(result, f, indent=1, sort_keys=True)` | Save analysis results as readable JSON with consistently ordered keys. |
| `analysis/split.py:9` | `train, test = [], []` | Start separate collections for training and held-out test measurements. |
| `analysis/split.py:10` | `for (index, row) in enumerate(rows)` | Track each measurement's position to make the split reproducible. |
| `analysis/split.py:11` | `if index % TEST_EVERY == TEST_OFFSET` | Select every third measurement, starting with the second, for testing. |
| `analysis/split.py:12` | `test.append(row)` | Reserve the selected measurement for held-out evaluation. |
| `analysis/split.py:14` | `train.append(row)` | Keep the remaining measurement in the training set. |

On the canvas they are marked as the assistant's inference until a person takes one over or
writes their own. One run on a six-file project: it shows the task can be carried out as written,
not how good the lines are on code nobody has described.
