import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.util.ArrayList;
import java.util.List;

/**
 * The two halves of references/lang-java.md §SQL Injection, run by JavaExamplesTest against a
 * recording Connection (there is no JDBC driver on the harness classpath). That shows which SQL
 * text reaches the driver and what arrives as a bound parameter; it does not exercise a real
 * driver's parameter binding.
 */
final class SqlInjection {
    private SqlInjection() {
    }

    static ResultSet bad(Connection conn, String name) throws SQLException {
        // bind-begin: java-sql-bad
        // BAD: string concatenation
        String query = "SELECT * FROM users WHERE name = '" + name + "'";
        Statement stmt = conn.createStatement();
        ResultSet rs = stmt.executeQuery(query);
        // bind-end: java-sql-bad
        return rs;
    }

    static List<String> good(Connection conn, String name) throws SQLException {
        List<String> names = new ArrayList<>();
        // bind-begin: java-sql-good
        // GOOD: parameterized query; try-with-resources releases both on every path (Domain 2)
        try (PreparedStatement ps = conn.prepareStatement(
                 "SELECT * FROM users WHERE name = ?")) {
            ps.setString(1, name);
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    names.add(rs.getString("name"));
                }
            }
        }
        // bind-end: java-sql-good
        return names;
    }
}
