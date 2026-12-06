import java.net.URI;
import java.net.URISyntaxException;
import java.net.UnknownHostException;
import java.util.Arrays;
import java.util.Collections;
import java.util.Set;
import java.util.TreeSet;

/**
 * The SSRF handler from references/lang-java.md, run by JavaExamplesTest. The region between
 * bind-begin / bind-end is quoted verbatim in the reference. GetMapping, RequestParam and
 * RestTemplate are compile-only stubs; the stub RestTemplate records the URI and fetches nothing.
 */
final class SsrfController {
    // The reference declares ALLOWED_HOSTS with Set.of, which is Java 9+ and absent from the
    // JDK 8 this compiles against. A naturally ordered TreeSet stands in because it fails the same
    // way: contains(null) throws NullPointerException. (Set.of's contains(null) throws too —
    // checked by hand on JDK 11.0.28, not here.) The IP literals keep the tests free of DNS.
    private static final Set<String> ALLOWED_HOSTS = Collections.unmodifiableSet(
        new TreeSet<>(Arrays.asList("api.example.com", "100.100.100.200", "8.8.8.8")));

    SsrfController(RestTemplate restTemplate) {
        this.restTemplate = restTemplate;
    }

    static boolean allowlistRejectsNullQueries() {
        try {
            ALLOWED_HOSTS.contains(null);
            return false;
        } catch (NullPointerException e) {
            return true;
        }
    }

    private static void assertPublicAddress(String host) throws UnknownHostException {
        SsrfGuard.check(host); // the bound guard in SsrfGuard.java
    }

    // bind-begin: java-ssrf-handler
    private final RestTemplate restTemplate; // the ssrfSafeRestTemplate bean, constructor-injected

    @GetMapping("/fetch")
    public String fetch(@RequestParam String url) throws UnknownHostException {
        URI uri;
        try {
            uri = new URI(url);
        } catch (URISyntaxException e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "bad url"); // not a 500
        }
        // getHost() is null when there is no server-based authority (https:foo, https:///x,
        // https://a_b.example.com/x), and Set.of(...).contains(null) throws — a 500. Check first.
        String host = uri.getHost();
        if (host == null || !"https".equals(uri.getScheme()) || !ALLOWED_HOSTS.contains(host)) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "blocked host");
        }
        assertPublicAddress(host);
        return restTemplate.getForObject(uri, String.class);
    }
    // bind-end: java-ssrf-handler
}
