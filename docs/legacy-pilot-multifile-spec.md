# Multi-file spec: surrogate-safe abbreviation & wrapping (Commons Lang)

Base: apache/commons-lang 9f8fbc028f3d2b85c851fd1f194331cbe2eb0bd2

Change behavior in BOTH `StringUtils` and `text/WordUtils` so no operation ever
splits a surrogate pair, and length limits count Unicode code points:

1. `StringUtils.abbreviate(String, int maxWidth)` and
   `abbreviate(String, int offset, int maxWidth)`:
   - maxWidth is in code points; result code-point count <= maxWidth when abbreviated.
   - Ellipsis "..." counts as 3 code points. Existing ASCII behavior unchanged
     (all existing tests must still pass). maxWidth < 4 still throws IAE.
   - Null/short-string behavior unchanged.
2. `StringUtils.abbreviateMiddle(String, String middle, int length)`:
   - length in code points; result code points <= length; never split pairs in
     head or tail; ASCII behavior unchanged; length < middle+2 behavior unchanged.
3. `WordUtils.wrap(String, int wrapLength, String newLineStr, boolean wrapLongWords[, String wrapOn])`:
   - wrapLength in code points; a line break never falls inside a surrogate pair;
     long-word breaking cuts on code-point boundaries; ASCII behavior unchanged.

Existing Maven tests for StringUtils/WordUtils must pass. Do not change public signatures.
