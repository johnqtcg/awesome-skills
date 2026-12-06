import java.util.Arrays;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLEngine;
import javax.net.ssl.SSLParameters;

/**
 * The TLS block from references/lang-java.md §TLS Configuration, run by JavaExamplesTest.
 * main() is the entry point of the child JVM that JavaExamplesTest starts with a java.security
 * override re-enabling TLSv1 / TLSv1.1: only there do the default and the configured protocol
 * lists differ, so only there can the test see that the quoted control takes effect.
 */
final class TlsControl {
    private TlsControl() {
    }

    static SSLEngine configured() throws Exception {
        // bind-begin: java-tls-control
        // NOT THE CONTROL: the name passed to getInstance does not set a minimum.
        // Measured on JDK 8u461: "SSL" enabled exactly the client protocols "TLS" did
        // ([TLSv1.3, TLSv1.2]), and "TLSv1.3" enabled TLSv1.2 as well — the name is a maximum.
        SSLContext ctx = SSLContext.getInstance("TLSv1.3");
        ctx.init(null, null, null); // default key and trust managers; before init,
                                    // getDefaultSSLParameters() throws IllegalStateException

        // THE CONTROL: the enabled-protocols list (and jdk.tls.disabledAlgorithms in java.security).
        // getDefaultSSLParameters() returns a copy: the list takes effect only where it is applied.
        SSLParameters params = ctx.getDefaultSSLParameters();
        params.setProtocols(new String[] {"TLSv1.3", "TLSv1.2"});
        SSLEngine engine = ctx.createSSLEngine();
        engine.setSSLParameters(params); // likewise SSLSocket.setSSLParameters(params);
                                         // JDK 11+: HttpClient.newBuilder().sslParameters(params)

        // Spring Boot application.yml — enabled-protocols is the minimum; server.ssl.protocol is not
        // server:
        //   ssl:
        //     enabled-protocols: TLSv1.3,TLSv1.2
        // bind-end: java-tls-control
        return engine;
    }

    public static void main(String[] args) throws Exception {
        SSLContext ctx = SSLContext.getInstance("TLSv1.3");
        ctx.init(null, null, null);
        System.out.println("default=" + Arrays.toString(ctx.createSSLEngine().getEnabledProtocols()));
        System.out.println("configured=" + Arrays.toString(configured().getEnabledProtocols()));
    }
}
