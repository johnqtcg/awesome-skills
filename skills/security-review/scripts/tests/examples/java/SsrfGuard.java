import java.net.InetAddress;
import java.net.UnknownHostException;

/**
 * The SSRF address guard from references/lang-java.md, compiled and run by
 * JavaExamplesTest. The region between bind-begin / bind-end is quoted verbatim in the
 * reference. Spring's exception types are stubbed below so the quoted code compiles as is.
 */
final class SsrfGuard {
    private SsrfGuard() {
    }

    // bind-begin: java-ssrf-guard
    // isSiteLocalAddress() knows only RFC 1918 for IPv4 and the deprecated fec0::/10 for IPv6,
    // so CGNAT 100.64.0.0/10 and ULA fc00::/7 are checked by hand — as is the NAT64 prefix
    // 64:ff9b::/96, which can carry 169.254.169.254. getAllByName already turns
    // ::ffff:a.b.c.d into an Inet4Address, so mapped loopback is caught as loopback.
    static boolean isNonPublic(InetAddress a) {
        if (a.isAnyLocalAddress() || a.isLoopbackAddress() || a.isLinkLocalAddress()
                || a.isSiteLocalAddress() || a.isMulticastAddress()) {
            return true;
        }
        byte[] b = a.getAddress();
        if (b.length == 4) {
            int b0 = b[0] & 0xff;
            int b1 = b[1] & 0xff;
            return b0 == 0 || b0 >= 240 || (b0 == 100 && (b1 & 0xc0) == 64);
        }
        if ((b[0] & 0xfe) == 0xfc) {
            return true;
        }
        boolean nat64 = b[0] == 0x00 && b[1] == 0x64 && (b[2] & 0xff) == 0xff && (b[3] & 0xff) == 0x9b;
        for (int i = 4; nat64 && i < 12; i++) {
            nat64 = b[i] == 0;
        }
        return nat64;
    }

    private static void assertPublicAddress(String host) throws UnknownHostException {
        for (InetAddress addr : InetAddress.getAllByName(host)) { // check EVERY A/AAAA record
            if (isNonPublic(addr)) {
                throw new ResponseStatusException(HttpStatus.FORBIDDEN, "blocked address");
            }
        }
    }
    // bind-end: java-ssrf-guard

    static void check(String host) throws UnknownHostException {
        assertPublicAddress(host);
    }
}
