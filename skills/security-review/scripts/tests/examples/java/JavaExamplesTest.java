import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.net.InetAddress;
import java.nio.charset.StandardCharsets;
import java.security.NoSuchAlgorithmException;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLEngine;
import javax.xml.XMLConstants;
import javax.xml.parsers.DocumentBuilderFactory;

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
        xmlFacts();
        tlsFacts();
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

    private static String parse(DocumentBuilderFactory f, String xml) throws Exception {
        return f.newDocumentBuilder()
            .parse(new ByteArrayInputStream(xml.getBytes(StandardCharsets.UTF_8)))
            .getDocumentElement().getTextContent();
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
            parse(DocumentBuilderFactory.newInstance(), xxe).contains("TOP-SECRET"));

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

        DocumentBuilderFactory fsp = DocumentBuilderFactory.newInstance();
        fsp.setFeature(XMLConstants.FEATURE_SECURE_PROCESSING, true);
        check("FEATURE_SECURE_PROCESSING does NOT disable DTDs (internal entity still expands)",
            "aaa".equals(parse(fsp, "<!DOCTYPE r [<!ENTITY a \"aaa\">]><r>&a;</r>")));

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
    }
}
