# Contributing

Thank you. Open an issue first for anything bigger than a typo, so we agree on the approach before you write code.
Security problems go through [SECURITY.md](SECURITY.md).

## Set up and test

You need Python 3.11 or newer and git, and Node.js 22.19 or newer. The core uses only the Python standard library.

```sh
npm install
npm test
```

`core/` is shared, byte for byte, with the other two plugins
([claude-swarm-bridge](https://github.com/rb1whitney/claude-swarm-bridge),
[agy-swarm-bridge](https://github.com/rb1whitney/agy-swarm-bridge),
[pi-swarm-bridge](https://github.com/rb1whitney/pi-swarm-bridge)). Change it in one, then follow
[core/README.md](core/README.md) to carry it to the others.

## Pull requests

- One change per pull request, with a test that fails before it and passes after.
- Keep the board format (`schema: 1`) backward compatible. A format change updates [core/PROTOCOL.md](core/PROTOCOL.md) too.
- Never weaken a check to make a test pass, and never add an option that skips a permission prompt.
- Document what is not obvious. Every command, and every function in `core/` of 15 lines or more, has a docstring: what it
  does, how it fails, and why it is done that way. A short function with a good name needs none. A test checks this.
- Add a line to `CHANGELOG.md` under `Unreleased`.

By contributing you agree to license your work under the Apache License 2.0 ([LICENSE](LICENSE)) and to follow the
[Code of Conduct](CODE_OF_CONDUCT.md).
