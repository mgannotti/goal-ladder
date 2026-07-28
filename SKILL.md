---
name: goal-ladder
description: Check whether a goal is actually connected to anything you do - whether it has a measure, whether any commitment at any horizon serves it, whether anything lands in the coming week, and whether too many goals compete at once. Trigger when the user says "/goal-ladder", "break down this goal", "are my goals connected to my work", "check my goals", or hands over goals with commitments.
---

# Goal Ladder

Goals usually fail structurally rather than through lack of effort. Nothing measures
them, no commitment references them, or six of them compete for the same week. This
finds the missing rung between intent and action.

## Inputs

A goal, or a list of them. Per goal: `statement`, optional `active`, `deadline`,
`measures` (a list), and `commitments` keyed by horizon - `quarterly`, `monthly`,
`weekly`, `daily`. A bare list of commitments is also accepted.

## How to run it

```
python scripts/goal_ladder.py --input goals.json --outdir out/goal-ladder
```

`--as-of 2026-07-27` pins today so deadline checks are reproducible.

## What it detects

- `GL001` **no measure** - an unfalsifiable goal cannot be finished, only abandoned. High.
- `GL002` **no commitments at any horizon** - the gap where goals actually die. High.
- `GL003` commitments exist but nothing lands weekly or daily.
- `GL004` the commitments do not visibly serve the measure.
- `GL005` more active goals than a week can carry.
- `GL006` the deadline has passed and the goal is still open.

## How to read the result

`sections.ladder` shows each goal with its measures, horizons, and whether the ladder is
`complete` - meaning it has both a measure and at least one commitment.

## Limits - state these when you report

- Nothing is generated. Missing rungs are reported as missing; this will not invent a
  commitment on your behalf.
- The measure-to-commitment link is lexical, so work described in different words than
  its measure will look disconnected when it is not.

## Guardrails

Reads a file and writes a report. Never edits goals, adds commitments, or schedules
anything. No network. No cloud writes.
