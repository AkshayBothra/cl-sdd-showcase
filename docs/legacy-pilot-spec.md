# Spec: StringUtils.maskMiddle
Add public static String maskMiddle(String str, int showStart, int showEnd, char mask) to org.apache.commons.lang3.StringUtils.
- null -> null
- showStart<0 or showEnd<0 -> IllegalArgumentException
- If code point count <= showStart+showEnd, return str unchanged
- Else return first showStart code points + mask repeated once per hidden code point + last showEnd code points
- Never split surrogate pairs (emoji count as one code point)
- Existing behavior unchanged
