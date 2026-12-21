# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Every run lists what you can do next, with a key and a reason when something is not possible yet. All screens draw
  that one list.
- `dashboard`: a web page for this repository's solves and board topics, on this machine only.
- Your request is kept word for word, and the reviewer checks each requirement in it. A PASS with an unmet requirement
  counts as CHANGES.
- Plain board topics are listed next to solves.
- `watch`: a live terminal view with a key for each action and a desktop notice when a run needs you. `--window`
  opens it beside your agent.
- `docs/usage.md`: six workflows on a practice project, step by step.

### Changed

- `apply` refuses when files changed after the review, names them, and applies them only with `--anyway`.

### Fixed

- `dashboard --open` no longer keeps the caller waiting while the browser runs.
- Files that only the test command creates, such as `__pycache__`, are no longer part of the result. Before, they made
  the review fail on changes the builder could not undo.
- A banner line that a user's own agent setup asks for is dropped from board posts, and agents are no longer prompted to
  comment on it.
- The reviewer no longer counts "I cannot run the tests" as an unmet requirement, which caused needless rebuilds.
- Asking for a change works on Python 3.11, and the dashboard starts at once on macOS.
- An open view stays on the run you are looking at when another one finishes.

### Security

- Looking for the test command no longer runs a `.venv` python that came with the repository.
- The dashboard answers malformed requests and drops clients that stop sending.
- Requests to a local Omnigent server never use a proxy or follow a redirect.

## [0.1.0]

### Added

- First release: give one problem to several coding agents, approve their plan, get a tested and reviewed diff, apply it.
- `demo` runs the whole flow on a throwaway project.
- The shared core in `core/`, identical in claude-swarm-bridge, agy-swarm-bridge and pi-swarm-bridge.
