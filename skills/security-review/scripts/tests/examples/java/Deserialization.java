import java.io.IOException;
import java.io.ObjectInputStream;

/**
 * The BAD half of references/lang-java.md §Unsafe Deserialization, run by JavaExamplesTest.
 * The GOOD half (Jackson) is not quoted from here: the harness compiles with a bare javac and
 * has no Jackson on its classpath.
 */
final class Deserialization {
    private Deserialization() {
    }

    static Object bad(HttpServletRequest request) throws IOException, ClassNotFoundException {
        // bind-begin: java-deserialization-bad
        // BAD: ObjectInputStream on untrusted data
        ObjectInputStream ois = new ObjectInputStream(request.getInputStream());
        Object obj = ois.readObject(); // reconstructs an arbitrary object graph from attacker bytes
        // bind-end: java-deserialization-bad
        return obj;
    }
}
