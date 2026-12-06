import java.net.URI;

/** Stub of Spring's RestTemplate for SsrfController: records what it was asked to fetch, fetches nothing. */
final class RestTemplate {
    URI requested;

    <T> T getForObject(URI url, Class<T> responseType) {
        requested = url;
        return null;
    }
}
