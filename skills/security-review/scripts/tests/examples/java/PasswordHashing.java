import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;

/**
 * The BAD half of references/lang-java.md §Password Hashing, run by JavaExamplesTest. The GOOD
 * half (BCryptPasswordEncoder) is not quoted from here: spring-security-crypto is not on the
 * harness classpath.
 */
final class PasswordHashing {
    private PasswordHashing() {
    }

    static byte[] bad(String password) throws NoSuchAlgorithmException {
        // bind-begin: java-password-bad
        // BAD: MD5 for password storage
        MessageDigest md = MessageDigest.getInstance("MD5");
        byte[] hash = md.digest(password.getBytes());
        // bind-end: java-password-bad
        return hash;
    }
}
