package secexamples

import "database/sql"

func handle(string) {}

// bind-begin: deferred-cleanup
// BAD: defer inside loop — nothing is closed until the function returns. Each rows not
// read to the end keeps its connection checked out, so the pool drains as ids grows.
func processAllDeferInLoop(db *sql.DB, ids []string) error {
	for _, id := range ids {
		rows, err := db.Query("SELECT name FROM items WHERE id = ?", id)
		if err != nil {
			return err
		}
		defer rows.Close() // runs at function return, not at the end of this iteration
		// Reads the first row only. Exhausting rows.Next() would close the rows on its
		// own; any early stop (one row, a break, an error return) leaves it open.
		if rows.Next() {
			var name string
			if err := rows.Scan(&name); err != nil {
				return err
			}
			handle(name)
		}
	}
	return nil
}

// GOOD: extract the body to a helper, so each rows is closed before the next query
func processAll(db *sql.DB, ids []string) error {
	for _, id := range ids {
		if err := processID(db, id); err != nil {
			return err
		}
	}
	return nil
}

func processID(db *sql.DB, id string) error {
	rows, err := db.Query("SELECT name FROM items WHERE id = ?", id)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		var name string
		if err := rows.Scan(&name); err != nil {
			return err
		}
		handle(name)
	}
	return rows.Err()
}

// bind-end: deferred-cleanup
