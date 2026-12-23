package dev.hoghm.idea;

/** A part whose height depends on the width that it gets, because its text or its buttons wrap. */
interface ForWidth {
    int heightFor(int width);
}
