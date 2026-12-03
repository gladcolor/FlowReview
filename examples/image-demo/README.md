# Image example: looking at intermediate pictures

A toy version of what PLUMB does, small enough to read in one sitting. A
striped scene is "captured" with every row shifted sideways (the wobble of a
rolling shutter on a shaking camera); the shift of each row is estimated
against a sharp reference and undone. It needs NumPy and nothing else.

```
project/restore.py        the program: make_scene, add_row_wobble, to_gray,
                          estimate_shifts, undo_shifts, main
runs/r_wobble_6.json      a recorded run with a 6-pixel wobble (repaired exactly)
runs/r_wobble_11.json     one with an 11-pixel wobble (beyond the 8-pixel search range)
make_runs.py              records both again
```

## What to look at

1. Open the `project` folder in VS Code, put the cursor in `main` of
   `restore.py` and run **Flow Review: Generate Flow for Function at Cursor**.
   `add_row_wobble` and the first `to_gray` sit side by side: neither feeds the
   other, both take `scene`.
2. Runs tab → **Import run record…** → select both files in `runs/`.
3. Pin `add_row_wobble`, `undo_shifts` and the `error = ...` step (the small
   control on each card, or `V`). The **Values** panel under the graph shows
   the captured image, the restored image and the error map of the run shown.
4. Runs tab → **Compare** the two runs. Each cell now shows A and B side by
   side. In A the error map is black: every row was put back. In B it has
   bright marks where the wobble exceeded the search range, and the restored
   image still shows bent bars there. The side panel names the earliest
   difference, `true_shifts`, and what was not held equal, `amplitude`.

The pictures are the recorder's previews: at most 256 pixels on the long side,
rows and columns skipped rather than averaged. A value that is not 8-bit (the
float error map) is stretched from its smallest to its largest value, and the
caption under the picture says so, so two such pictures are not on the same
brightness scale. Images that come from OpenCV are blue-green-red; tick
"blue-green-red images" in the panel to show them with red and blue swapped.

## Recording the runs again

```
python make_runs.py
```

runs `project/restore.py` twice under the optional recorder. Do this after
changing `restore.py` or upgrading the analyzer: a run record names the graph
version it was recorded against.
