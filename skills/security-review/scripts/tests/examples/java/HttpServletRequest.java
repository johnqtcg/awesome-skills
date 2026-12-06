import java.io.ByteArrayInputStream;
import java.io.InputStream;

/** Stub of the servlet request: carries the attacker's bytes into Deserialization's quoted BAD region. */
final class HttpServletRequest {
    private final byte[] body;

    HttpServletRequest(byte[] body) {
        this.body = body.clone();
    }

    InputStream getInputStream() {
        return new ByteArrayInputStream(body);
    }
}
