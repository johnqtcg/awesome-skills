Quick · Full

In `database/sql`, **`MaxOpenConns` defaults to 0, meaning unlimited**, and **`MaxIdleConns` defaults to 2**. The docs say the idle default "may change in a future release" ([pkg.go.dev, go1.27.5](https://pkg.go.dev/database/sql#DB.SetMaxOpenConns)).

Key numbers: MaxOpenConns = 0 and MaxIdleConns = 2 (go1.27.5 docs, read 2026-12-23; `High`, `Official`)

Reusable queries: `Go database/sql SetMaxOpenConns SetMaxIdleConns default value site:pkg.go.dev`, `"default max idle connections" "database/sql" site:go.dev` (not run)