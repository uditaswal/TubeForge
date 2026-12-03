# Pose-sheet prompts (Codex image tool, one call per sheet)

Attach the reference image (and, for a second character, the first sheet as a style anchor). Run once with `codex exec --json --skip-git-repo-check -s read-only -C <empty dir> -i <ref> [-i <sheet>] -- "<prompt>"`;
the picture is the newest PNG in `~/.codex/generated_images/<thread id>/`. `--json` prints the exact token usage.

Rules that matter: flat pure #00FF00 background, six cells in a 3x2 grid with wide margins, same character/size/line weight in every cell, **eyes wide open** in every pose except lying ones.
Cell order must match `library_build.SHEETS` (a sheet that does not fit the grid raises "a pose cell is empty"). The four prompts used for the pilot are in the 3 Dec session notes and follow this template:

    Character model sheet of <character: look, clothes, props> in the same art style as the attached images ... Eyes WIDE OPEN in every standing/kneeling pose; closed only in lying poses.
    Six poses on a flat pure #00FF00 green background (no shadows, no text, no frames, wide empty margin between cells, every figure fully inside its cell). Cells left to right, top to bottom:
    1. <stand> 2. <point> 3. <kneel> 4. <lie> 5. <extra> 6. <extra>

Backgrounds: one call, four vertical 9:16 panels side by side, lower third calm and uncluttered, no characters, no text.

## Second Hanuman sheet (3 Dec): the empty-handed flight and the expressions
Cells: 1 flying, both fists closed and EMPTY (the first flight was cut from the carrying pose and still had an open palm posed to hold the mountain); 2 stand fierce; 3 stand grief;
4 one fist raised high (`raise_sword`); 5 pointing, fierce; 6 kneeling in grief. Prompt rule that matters: "both hands are EMPTY (no mountain, no mace, no object anywhere)", eyes open in every pose.
Cost of the call: 63,757 input tokens (43,136 cached), 431 output, 136 s; the 5-hour window stayed at 2 %, the week at 23 %.
