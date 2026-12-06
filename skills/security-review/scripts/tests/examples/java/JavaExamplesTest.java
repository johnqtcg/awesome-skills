import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.ObjectInputStream;
import java.io.ObjectOutputStream;
import java.io.Serializable;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Proxy;
import java.net.InetAddress;
import java.nio.charset.StandardCharsets;
import java.security.NoSuchAlgorithmException;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.Statement;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.TimeUnit;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLEngine;
import javax.net.ssl.SSLParameters;
import javax.xml.XMLConstants;
import javax.xml.parsers.DocumentBuilderFactory;
import javax.xml.parsers.SAXParserFactory;
import org.xml.sax.helpers.DefaultHandler;

/**
 * Executable checks for the claims in references/lang-java.md. Java 8 syntax on purpose:
 * it is the oldest JDK the reference discusses. Exit status 0 = every claim held.
 */
public final class JavaExamplesTest {
    private static int failures = 0;

    private static void check(String label, boolean ok) {
        System.out.println((ok ? "  ok   " : "  FAIL ") + label);
        if (!ok) {
            failures++;
        }
    }

    public static void main(String[] args) throws Exception {
        ssrfGuard();
        ssrfHandler();
        xmlFacts();
        tlsFacts();
        deserialization();
        sqlInjection();
        passwordHashing();
        if (failures > 0) {
            System.out.println(failures + " check(s) failed");
            System.exit(1);
        }
        System.out.println("all java security example checks passed");
    }

    private static void ssrfGuard() throws Exception {
        System.out.println("SSRF guard (IP literals: no DNS involved)");
        String[] blocked = {"127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.1.1", "169.254.169.254",
            "0.0.0.0", "100.64.0.1", "100.100.100.200", "224.0.0.1", "255.255.255.255",
            "::1", "::", "fe80::1", "fd00::1", "fc00::1", "fec0::1", "ff02::1", "::ffff:127.0.0.1",
            "64:ff9b::a9fe:a9fe"};
        String[] allowed = {"8.8.8.8", "1.1.1.1", "100.63.255.255", "100.128.0.1", "2606:4700::1111",
            "64:ff9b:1::1"};
        for (String ip : blocked) {
            check("blocks " + ip, SsrfGuard.isNonPublic(InetAddress.getByName(ip)));
        }
        for (String ip : allowed) {
            check("allows " + ip, !SsrfGuard.isNonPublic(InetAddress.getByName(ip)));
        }
        // Why the hand checks exist: the JDK predicates alone pass these.
        for (String ip : new String[] {"100.100.100.200", "fd00::1", "64:ff9b::a9fe:a9fe"}) {
            InetAddress a = InetAddress.getByName(ip);
            check("JDK predicates alone miss " + ip, !(a.isAnyLocalAddress() || a.isLoopbackAddress()
                || a.isLinkLocalAddress() || a.isSiteLocalAddress() || a.isMulticastAddress()));
        }
        boolean threw = false;
        try {
            SsrfGuard.check("100.100.100.200");
        } catch (ResponseStatusException e) {
            threw = true;
        }
        check("assertPublicAddress rejects the CGNAT metadata address", threw);
    }

    /** The status the handler answered with, "fetched" if it reached RestTemplate, or the exception. */
    private static String fetchOutcome(String url) {
        RestTemplate rest = new RestTemplate();
        try {
            new SsrfController(rest).fetch(url);
            return rest.requested == null ? "returned without fetching" : "fetched " + rest.requested;
        } catch (ResponseStatusException e) {
            return e.getMessage();
        } catch (Exception e) {
            return e.getClass().getName(); // NullPointerException here is the 500 the handler must avoid
        }
    }

    private static void ssrfHandler() {
        System.out.println("SSRF handler (stub RestTemplate records the URI, fetches nothing)");
        // Anti-vacuity: the stand-in allowlist must fail on null the way Set.of does, or the
        // null-host checks below could not catch a handler that calls contains(null).
        check("the allowlist stand-in throws on contains(null), as Set.of does",
            SsrfController.allowlistRejectsNullQueries());
        for (String url : new String[] {"https://a_b.example.com/x", "https:foo", "https:///x"}) {
            String out = fetchOutcome(url);
            check("no host (" + url + ") is a 403, not a NullPointerException: " + out,
                out.equals("FORBIDDEN blocked host"));
        }
        String[][] cases = {
            {"https://exa mple.com/x", "BAD_REQUEST bad url"},
            {"http://api.example.com/x", "FORBIDDEN blocked host"},
            {"https://evil.example/x", "FORBIDDEN blocked host"},
            {"https://100.100.100.200/latest/meta-data/", "FORBIDDEN blocked address"},
            {"https://8.8.8.8/x", "fetched https://8.8.8.8/x"},
        };
        for (String[] c : cases) {
            String out = fetchOutcome(c[0]);
            check(c[0] + " -> " + out, out.equals(c[1]));
        }
    }

    private static String parse(DocumentBuilderFactory f, String xml) throws Exception {
        return f.newDocumentBuilder()
            .parse(new ByteArrayInputStream(xml.getBytes(StandardCharsets.UTF_8)))
            .getDocumentElement().getTextContent();
    }

    private static String parse(SAXParserFactory f, String xml) throws Exception {
        final StringBuilder text = new StringBuilder();
        f.newSAXParser().parse(new ByteArrayInputStream(xml.getBytes(StandardCharsets.UTF_8)),
            new DefaultHandler() {
                @Override
                public void characters(char[] ch, int start, int length) {
                    text.append(ch, start, length);
                }
            });
        return text.toString();
    }

    /** True if parsing returned the file's contents. A refusal is detected by behaviour: the error
     * text is localised, so no message is matched. */
    private static boolean readsSecret(DocumentBuilderFactory f, String xml) {
        try {
            return parse(f, xml).contains("TOP-SECRET");
        } catch (Exception e) {
            return false;
        }
    }

    private static boolean readsSecret(SAXParserFactory f, String xml) {
        try {
            return parse(f, xml).contains("TOP-SECRET");
        } catch (Exception e) {
            return false;
        }
    }

    private static DocumentBuilderFactory explicitFsp() throws Exception {
        DocumentBuilderFactory f = DocumentBuilderFactory.newInstance();
        f.setFeature(XMLConstants.FEATURE_SECURE_PROCESSING, true);
        return f;
    }

    private static void xmlFacts() throws Exception {
        System.out.println("XML parser defaults (JDK built-in JAXP)");
        File secret = File.createTempFile("xxe", ".txt");
        secret.deleteOnExit();
        try (FileOutputStream out = new FileOutputStream(secret)) {
            out.write("TOP-SECRET".getBytes(StandardCharsets.UTF_8));
        }
        String xxe = "<!DOCTYPE r [<!ENTITY x SYSTEM \"" + secret.toURI() + "\">]><r>&x;</r>";
        check("default DocumentBuilderFactory reads a local file through an external entity (XXE applies)",
            readsSecret(DocumentBuilderFactory.newInstance(), xxe));

        StringBuilder bomb = new StringBuilder("<!DOCTYPE r [<!ENTITY e0 \"lol\">");
        for (int i = 1; i <= 10; i++) {
            bomb.append("<!ENTITY e").append(i).append(" \"");
            for (int j = 0; j < 10; j++) {
                bomb.append("&e").append(i - 1).append(';');
            }
            bomb.append("\">");
        }
        bomb.append("]><r>&e10;</r>");
        String bombError = null;
        try {
            parse(DocumentBuilderFactory.newInstance(), bomb.toString());
        } catch (Exception e) {
            bombError = String.valueOf(e.getMessage());
        }
        // JAXP00010001 is the JDK's entity-expansion-limit code; the message text is localised.
        check("default parser refuses a billion-laughs document (JAXP00010001): " + bombError,
            bombError != null && bombError.contains("JAXP00010001"));

        // FEATURE_SECURE_PROCESSING: both halves of the claim, plus what undoes it.
        check("getFeature(FEATURE_SECURE_PROCESSING) is already true on the default factory that read the file",
            DocumentBuilderFactory.newInstance().getFeature(XMLConstants.FEATURE_SECURE_PROCESSING));
        check("explicit FEATURE_SECURE_PROCESSING blocks the external-entity file read (DocumentBuilderFactory)",
            !readsSecret(explicitFsp(), xxe));
        SAXParserFactory sax = SAXParserFactory.newInstance();
        check("default SAXParserFactory reads the file too", readsSecret(sax, xxe));
        SAXParserFactory saxFsp = SAXParserFactory.newInstance();
        saxFsp.setFeature(XMLConstants.FEATURE_SECURE_PROCESSING, true);
        check("explicit FEATURE_SECURE_PROCESSING blocks the external-entity file read (SAXParserFactory)",
            !readsSecret(saxFsp, xxe));
        check("FEATURE_SECURE_PROCESSING does NOT disable DTDs (internal entity still expands)",
            "aaa".equals(parse(explicitFsp(), "<!DOCTYPE r [<!ENTITY a \"aaa\">]><r>&a;</r>")));
        DocumentBuilderFactory reopened = explicitFsp();
        reopened.setAttribute(XMLConstants.ACCESS_EXTERNAL_DTD, "all");
        check("an ACCESS_EXTERNAL_DTD attribute outranks FEATURE_SECURE_PROCESSING (file read again)",
            readsSecret(reopened, xxe));
        String previous = System.getProperty("javax.xml.accessExternalDTD");
        System.setProperty("javax.xml.accessExternalDTD", "all");
        try {
            check("the javax.xml.accessExternalDTD system property outranks it too (file read again)",
                readsSecret(explicitFsp(), xxe));
        } finally {
            if (previous == null) {
                System.clearProperty("javax.xml.accessExternalDTD");
            } else {
                System.setProperty("javax.xml.accessExternalDTD", previous);
            }
        }

        DocumentBuilderFactory strict = DocumentBuilderFactory.newInstance();
        strict.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);
        boolean refused = false;
        try {
            parse(strict, xxe);
        } catch (Exception e) {
            refused = true;
        }
        check("disallow-doctype-decl refuses any DOCTYPE", refused);
    }

    private static Set<String> clientProtocols(String algorithm) throws Exception {
        SSLContext ctx = SSLContext.getInstance(algorithm);
        ctx.init(null, null, null);
        SSLEngine engine = ctx.createSSLEngine();
        engine.setUseClientMode(true);
        return new HashSet<>(Arrays.asList(engine.getEnabledProtocols()));
    }

    /** Runs mainClass in a fresh JVM (same JDK, same classpath) and returns its merged output. */
    private static String childJvm(String mainClass, String... jvmArgs) throws Exception {
        List<String> cmd = new ArrayList<>();
        cmd.add(new File(new File(System.getProperty("java.home"), "bin"), "java").getPath());
        cmd.addAll(Arrays.asList(jvmArgs));
        cmd.add("-Djava.io.tmpdir=" + System.getProperty("java.io.tmpdir"));
        cmd.add("-cp");
        cmd.add(System.getProperty("java.class.path"));
        cmd.add(mainClass);
        Process p = new ProcessBuilder(cmd).redirectErrorStream(true).start();
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        try (InputStream in = p.getInputStream()) {
            byte[] buf = new byte[4096];
            for (int n; (n = in.read(buf)) > 0; ) {
                out.write(buf, 0, n);
            }
        }
        if (!p.waitFor(120, TimeUnit.SECONDS)) {
            p.destroyForcibly();
            throw new IllegalStateException("child JVM timed out: " + cmd);
        }
        return out.toString("UTF-8");
    }

    private static String line(String output, String prefix) {
        for (String l : output.split("\\R")) {
            if (l.startsWith(prefix)) {
                return l.substring(prefix.length());
            }
        }
        return null;
    }

    private static void tlsFacts() throws Exception {
        System.out.println("SSLContext.getInstance(name) does not set a minimum");
        check("\"SSL\" enables the same client protocols as \"TLS\": " + clientProtocols("SSL"),
            clientProtocols("SSL").equals(clientProtocols("TLS")));
        Set<String> v13;
        try {
            v13 = clientProtocols("TLSv1.3");
        } catch (NoSuchAlgorithmException e) {
            System.out.println("  SKIP TLSv1.3 not supported by this JDK");
            return;
        }
        check("\"TLSv1.3\" is a maximum, not a pin: it also enables TLSv1.2 " + v13, v13.contains("TLSv1.2"));

        System.out.println("The enabled-protocols control (quoted block: TlsControl.configured)");
        boolean uninitialised = false;
        try {
            SSLContext.getInstance("TLSv1.3").getDefaultSSLParameters();
        } catch (IllegalStateException e) {
            uninitialised = true;
        }
        check("getDefaultSSLParameters() before init throws IllegalStateException", uninitialised);
        SSLContext ctx = SSLContext.getInstance("TLSv1.3");
        ctx.init(null, null, null);
        SSLParameters copy = ctx.getDefaultSSLParameters();
        copy.setProtocols(new String[] {"TLSv1.2"});
        check("getDefaultSSLParameters() is a copy: editing it leaves a new engine at "
                + Arrays.toString(ctx.createSSLEngine().getEnabledProtocols()),
            !Arrays.asList(ctx.createSSLEngine().getEnabledProtocols()).equals(Arrays.asList("TLSv1.2")));
        check("the quoted block's engine enables exactly [TLSv1.3, TLSv1.2]",
            Arrays.asList(TlsControl.configured().getEnabledProtocols()).equals(Arrays.asList("TLSv1.3", "TLSv1.2")));

        // Under the default java.security the list above IS the default, so the in-process check
        // cannot tell an applied control from a missing one. A child JVM whose java.security
        // re-enables TLSv1 / TLSv1.1 can: there the default engine offers them.
        File security = File.createTempFile("reenable-tls11", ".security");
        security.deleteOnExit();
        try (FileOutputStream out = new FileOutputStream(security)) {
            out.write("jdk.tls.disabledAlgorithms=SSLv3, RC4\n".getBytes(StandardCharsets.UTF_8));
        }
        String child = childJvm("TlsControl", "-Djava.security.properties=" + security.getPath());
        String defaults = line(child, "default=");
        String configured = line(child, "configured=");
        if (defaults == null || configured == null) {
            check("child JVM printed its protocol lists:\n" + child, false);
        } else if (!defaults.contains("TLSv1.1")) {
            System.out.println("  SKIP java.security override not honoured here (default " + defaults + ")");
        } else {
            check("with TLSv1.1 re-enabled in java.security the default engine offers it: " + defaults, true);
            check("and the quoted control removes it: " + configured, configured.equals("[TLSv1.3, TLSv1.2]"));
        }
    }

    /** Stands in for any Serializable class on the classpath: its readObject records that it ran. */
    static final class Probe implements Serializable {
        private static final long serialVersionUID = 1L;
        static boolean readObjectRan = false;

        private void readObject(ObjectInputStream in) throws java.io.IOException, ClassNotFoundException {
            in.defaultReadObject();
            readObjectRan = true;
        }
    }

    private static void deserialization() throws Exception {
        System.out.println("Unsafe deserialization (quoted BAD block: Deserialization.bad)");
        ByteArrayOutputStream attacker = new ByteArrayOutputStream();
        try (ObjectOutputStream out = new ObjectOutputStream(attacker)) {
            out.writeObject(new Probe());
        }
        Object obj = Deserialization.bad(new HttpServletRequest(attacker.toByteArray()));
        check("the stream, not the caller, picks the class: got " + obj.getClass().getSimpleName(), obj instanceof Probe);
        check("and that class's readObject ran during readObject() — no gadget library involved",
            Probe.readObjectRan);
    }

    /** A Connection that records SQL text and bound parameters; it talks to no database. */
    private static Connection recordingConnection(final List<String> log) {
        final InvocationHandler rows = (proxy, m, a) -> {
            if (m.getName().equals("close")) {
                log.add("close rows");
            }
            return m.getName().equals("next") ? Boolean.FALSE : null;
        };
        final InvocationHandler statement = (proxy, m, a) -> {
            if (m.getName().startsWith("set")) {
                log.add("param " + a[0] + " = " + a[1]);
                return null;
            }
            if (m.getName().equals("close")) {
                log.add("close statement");
                return null;
            }
            if (m.getName().equals("executeQuery")) {
                if (a != null) {
                    log.add("execute " + a[0]);
                }
                return Proxy.newProxyInstance(ResultSet.class.getClassLoader(), new Class<?>[] {ResultSet.class}, rows);
            }
            return null;
        };
        return (Connection) Proxy.newProxyInstance(Connection.class.getClassLoader(), new Class<?>[] {Connection.class},
            (proxy, m, a) -> {
                if (m.getName().equals("createStatement")) {
                    return Proxy.newProxyInstance(Statement.class.getClassLoader(), new Class<?>[] {Statement.class}, statement);
                }
                if (m.getName().equals("prepareStatement")) {
                    log.add("prepare " + a[0]);
                    return Proxy.newProxyInstance(PreparedStatement.class.getClassLoader(),
                        new Class<?>[] {PreparedStatement.class}, statement);
                }
                return null;
            });
    }

    private static void sqlInjection() throws Exception {
        System.out.println("SQL injection (recording Connection: shows the text sent to the driver, not a real driver)");
        String name = "x' OR '1'='1";
        List<String> bad = new ArrayList<>();
        SqlInjection.bad(recordingConnection(bad), name);
        check("BAD: the input's quote ends the literal and its OR becomes SQL: " + bad,
            bad.equals(Arrays.asList("execute SELECT * FROM users WHERE name = 'x' OR '1'='1'")));
        List<String> good = new ArrayList<>();
        SqlInjection.good(recordingConnection(good), name);
        check("GOOD: the SQL text is fixed, the input arrives only as parameter 1, and both resources are closed: " + good,
            good.equals(Arrays.asList("prepare SELECT * FROM users WHERE name = ?", "param 1 = " + name,
                "close rows", "close statement")));
    }

    private static void passwordHashing() throws Exception {
        System.out.println("Password hashing (quoted BAD block: PasswordHashing.bad)");
        byte[] a = PasswordHashing.bad("hunter2");
        byte[] b = PasswordHashing.bad("hunter2");
        check("BAD: MD5 is unsalted — two accounts with one password store the same 16-byte value",
            a.length == 16 && Arrays.equals(a, b));
    }
}
