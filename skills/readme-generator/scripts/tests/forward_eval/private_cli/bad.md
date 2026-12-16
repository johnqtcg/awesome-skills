# acme-deploy-tools

Command-line helper that plans Acme deployments.

![CI](https://github.com/acme/acme-deploy-tools/actions/workflows/ci.yml/badge.svg)
![License](https://img.shields.io/badge/license-MIT-blue)
![Release](https://img.shields.io/github/v/release/acme/acme-deploy-tools)

## Installation

```bash
npm install -g acme-deploy-tools
```

Requires Node.js `>=20` (from the `engines` field in `package.json`).

## Usage

```bash
acme-deploy --help
```

The `acme-deploy` executable is registered through the `bin` field and resolves to
`bin/acme-deploy.js`.

## Commands

```bash
npm test
npm run lint
```

## Testing

```bash
npm test
```

Tests live in `test/` and run on the Node built-in test runner; CI runs them on every push
(`.github/workflows/ci.yml`).

## Maintenance

Update this README when the `bin` entry, the scripts in `package.json`, or the minimum Node
version change.

## License

MIT — see `LICENSE`.
