# Golden Example — Service With Integration Tests and Service Containers

Load this file only when the repository uses service containers (databases, caches) for integration tests.

- **Repository shape**: single-module service
- **Execution path**: `make ci` for core gate, `make test-api-integration` for integration
- **Service containers**: MySQL and Redis for integration tests

## Complete Workflow

```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:

concurrency:
  # per-PR group (by number: head_ref is a bare branch name, so two forks'
  # `patch-1` would share it); per-commit on push so main runs never collide
  group: ${{ github.workflow }}-${{ github.event.pull_request.number || github.sha }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}

permissions:
  contents: read

jobs:
  ci:
    name: Format · Test · Lint · Build
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false

      - name: Set up Go
        uses: actions/setup-go@v7
        with:
          go-version-file: go.mod
          cache: true

      # The Makefile owns the golangci-lint pin; a second copy here would drift.
      - name: Install tools
        run: make install-tools

      - name: Run CI gate
        run: make ci COVER_MIN=80

  api-integration:
    name: API Integration
    runs-on: ubuntu-latest
    if: github.event_name == 'push' || github.event_name == 'schedule'
    timeout-minutes: 20
    services:
      mysql:
        image: mysql:8.0
        env:
          MYSQL_ROOT_PASSWORD: testpass
          MYSQL_DATABASE: testdb
        ports:
          - 3306:3306
        options: >-
          --health-cmd="mysqladmin ping -h localhost"
          --health-interval=10s
          --health-timeout=5s
          --health-retries=5
      redis:
        image: redis:7-alpine
        ports:
          - 6379:6379
        options: >-
          --health-cmd="redis-cli ping"
          --health-interval=10s
          --health-timeout=5s
          --health-retries=5
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false

      - name: Set up Go
        uses: actions/setup-go@v7
        with:
          go-version-file: go.mod
          cache: true

      - name: Run integration tests
        run: make test-api-integration
        env:
          DB_HOST: 127.0.0.1
          DB_PORT: 3306
          DB_USER: root
          DB_PASS: testpass
          DB_NAME: testdb
          REDIS_ADDR: 127.0.0.1:6379
```

## Output Summary

| Field | Value |
|-------|-------|
| Repository shape | single-module service |
| Jobs | ci, api-integration |
| ci execution path | `make target` → `make ci COVER_MIN=80` |
| api-integration execution path | `make target` → `make test-api-integration` |
| Service containers | mysql:8.0, redis:7-alpine |
| Trigger | PR: ci only; push: ci + api-integration |
| Permissions | `contents: read` |
| Missing targets | none |
