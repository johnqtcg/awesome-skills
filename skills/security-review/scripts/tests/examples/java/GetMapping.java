/** Compile-only stub of Spring's @GetMapping so SsrfController's quoted region compiles unchanged. */
@interface GetMapping {
    String[] value() default {};
}
