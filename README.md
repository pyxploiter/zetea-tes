# ZeTEA Task Execution Score

Compute the Task Execution Score (TES) for one activity from its task graph and ordered step predictions. The script uses the Python 3.10+ standard library.

## Run the example

`examples/prediction.json` contains a saved ZeTEA-M prediction for EgoPER recording `quesadilla_u1_a2_error_029`. ZeTEA-M correctly flagged all three annotated mistakes, at 2.1–10.0 s (step 1), 54.4–68.3 s (outside action), and 76.5–84.1 s (step 7).

```sh
python3 score_tes.py examples/prediction.json --graph egoper_task_graph.json
```

```text
Task Execution Score (TES):   0.275862
Completion (C):               0.500000
Dependency satisfaction (D): 0.400000 (2/5 checked edges satisfied)
Redundancy (R):               0.111111 (repeats: 0, outside actions: 1)
```

Four of the eight required steps receive credit, so `C = 4/8`. Two of the five checked dependencies are satisfied, so `D = 2/5`. The one outside action gives `R = 1/(8 + 1) = 1/9`. Substituting those values into the TES formula below gives `8/29 ≈ 0.275862`.

## Prediction file format

Supply a UTF-8 JSON object with an `activity` and ordered `segments`.

| Field | Meaning |
| --- | --- |
| `activity` | Activity key in the graph catalog. You can also supply it as `--activity quesadilla`. The command-line option takes precedence. |
| `segments` | Array of predictions in execution order. Keep every attempt, including adjacent repeats. An empty array represents an execution with no predicted steps. |
| `segments[].matched_step_id` | Integer ID of a graph step, `0` for background, or `-1` for an outside action. |
| `segments[].has_error` | JSON boolean. A graph step receives credit 1 for `false` and 0 for `true`. Background is skipped and an outside action contributes to redundancy. |

Timestamps are optional metadata. The scorer uses the order of the `segments` array.

## Task graph input

`egoper_task_graph.json` has an `activities` object with `coffee`, `oatmeal`, `pinwheels`, `quesadilla`, and `tea`. Each graph preserves the official action IDs, dependencies and step descriptions. The official START and END nodes and their edges are preserved under `sentinels`. TES uses the required action nodes and their dependencies. The catalog records the SHA-256 hashes of the source task graph and annotation vocabulary. [Official EgoPER release](https://github.com/robert80203/EgoPER_official)

For a custom activity, pass a JSON file containing a single task graph with `--graph`, or embed that graph as a `graph` field in the prediction JSON and omit `--graph`.

| Graph field | Meaning |
| --- | --- |
| `nodes` | Nonempty array of distinct positive integer IDs for required steps. |
| `edges` | Array of unique `[prerequisite, dependent_step]` pairs, using IDs from `nodes`. Use `[]` for independent steps. The graph must be acyclic. |
| `descriptions` | Optional object mapping string step IDs to display labels, such as `{"1": "Place tortilla on cutting board"}`. |

## Scoring

- **Completion (C)** averages the maximum credit for each required step. The first occurrence with that credit defines the selected position. Missing steps receive zero credit.
- **Dependency satisfaction (D)** checks edges whose target has positive credit. An edge is satisfied if the selected prerequisite occurred earlier and no selected step comparable to both endpoints falls between them. Two steps are comparable if either can reach the other through graph edges. With zero checked edges, `D = 1`.
- **Redundancy (R)** is `W / (N + W)`, where `N` is the number of required steps and `W` is the number of outside actions plus `0.3` times the number of repeat occurrences. Every occurrence of a required step after its first counts as a repeat, including failed attempts.

TES is `C * 2 * D * (1 - R) / (D + 1 - R)`. A zero denominator gives TES 0. The result is in `[0, 1]`.
