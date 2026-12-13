<!-- Base branch: `dev` (or an integration branch that targets `dev`). Only the release PR `dev` → `main` targets `main`. Use `Refs #n` here; `Closes #n` goes in the release PR. See CONTRIBUTING.md. -->

## What

<!-- 1-3 sentences: what changes and why. -->

## How

<!-- Bullet points of the approach, if non-trivial. -->

## Verification

- [ ] `python -m pytest -q -m "not install"` passes locally
- [ ] Bug fix: the test that reproduces it is included; paste its failing (red) run and the passing (green) run
- [ ] Feature: acceptance criteria listed here, each covered by a test
- [ ] Docs updated where relevant

## Notes

<!-- Anything reviewers should know: trade-offs, follow-ups, deferred items. -->
