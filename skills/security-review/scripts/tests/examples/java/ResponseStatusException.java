/** Stub of Spring's ResponseStatusException so SsrfGuard's quoted region compiles unchanged. */
final class ResponseStatusException extends RuntimeException {
    private static final long serialVersionUID = 1L;

    ResponseStatusException(HttpStatus status, String reason) {
        super(status + " " + reason);
    }
}
