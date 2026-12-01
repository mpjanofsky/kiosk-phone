// SPDX-License-Identifier: Apache-2.0
package kioskvoip.bridge;

import static org.junit.jupiter.api.Assertions.*;

import java.util.Arrays;
import java.util.List;
import org.junit.jupiter.api.Test;

/** Edge cases around {@link CallerMatch} and URL buttons that need callers. */
class CallerMatchEdgeTest {
    @Test void nullAndBlankCaller() {
        CallerMatch m = new CallerMatch("**620");
        assertFalse(m.matches(null));
        assertFalse(m.matches(""));
        assertFalse(m.matches("   "));
        assertTrue(new CallerMatch("*").matches(null), "'*' means every caller, even an unknown one");
    }

    @Test void emptyEntriesAndWhitespaceInList() {
        CallerMatch m = new CallerMatch(",, **620 ,,\t*R20K* ,");
        assertFalse(m.everyone());
        assertTrue(m.matches("ALP (**620)"));
        assertTrue(m.matches("Akuvox R20K (1)"));
        assertFalse(m.matches("Other (7)"));
    }

    @Test void caseIgnoredEverywhere() {
        assertTrue(new CallerMatch("HAUSTÜR").matches("haustür (1)"));
        assertTrue(new CallerMatch("*r20k*").matches("AKUVOX R20K (1)"));
        assertTrue(new CallerMatch("AB*").matches("ab12"));
    }

    @Test void spacesInsideEntryAndCaller() {
        assertTrue(new CallerMatch("Front Door").matches("Front Door (**620)"));
        assertTrue(new CallerMatch("**620").matches("  ALP (  **620  )  "));
        assertFalse(new CallerMatch("Front").matches("Front Door (**620)"));
    }

    @Test void nameVsNumberSeparate() {
        CallerMatch byName = new CallerMatch("1001");
        assertTrue(byName.matches("Gate (1001)"));
        assertFalse(byName.matches("1001 Gate (55)"), "a number entry is not a substring of the name");
        assertTrue(new CallerMatch("Gate").matches("Gate"), "bare text with no parentheses");
    }

    @Test void entryIsWholeCallerText() {
        assertTrue(new CallerMatch("ALP-600 (**620)").matches("ALP-600 (**620)"));
    }

    @Test void nameWithParenthesesAndNoNumber() {
        assertTrue(new CallerMatch("**620").matches("Door (back) (**620)"));
        assertTrue(new CallerMatch("Door (back)").matches("Door (back) (**620)"));
    }

    @Test void starOnlyVariants() {
        assertTrue(new CallerMatch("**").matches("Anyone (1)"), "'**' behaves like '*' (documented?)");
        assertTrue(new CallerMatch("*,**620").matches("Anyone (1)"));
    }

    @Test void midStarIsLiteral() {
        assertFalse(new CallerMatch("06*11").matches("Office (0611)"));
        assertFalse(new CallerMatch("06*11").matches("Office (06X11)"));
    }

    @Test void singleLeadingStarOnNumberIsNotContains() {
        CallerMatch m = new CallerMatch("*620*");
        assertTrue(m.matches("D (**620)"));
        assertTrue(m.matches("D (6201)"));
        assertFalse(m.matches("D (1620)"), "on a number '*620*' is starts-with, not contains");
    }

    @Test void hashAndPlusNumbers() {
        assertTrue(new CallerMatch("#5").matches("X (#5)"));
        assertTrue(new CallerMatch("+49611*").matches("X (+496112)"));
        assertFalse(new CallerMatch("0611*").matches("X (+496112)"));
    }

    @Test void urlButtonsSkippedForBlankCallerSettings() {
        List<String> spec = Arrays.asList("Open | url:http://door/open | mdi:door", "Hang | dtmf:5");
        for (String callers : new String[] {null, "", "  ", " , "}) {
            CallButtons b = new CallButtons(spec, callers);
            assertEquals(1, b.forCaller("X (1)").size(), "callers=" + callers);
            assertEquals(1, b.problems().size());
        }
    }

    @Test void urlButtonsKeptWhenCallersSetAndOnlyForThem() {
        CallButtons b = new CallButtons(Arrays.asList("Open | get:http://door/open"), "**620");
        assertTrue(b.problems().isEmpty());
        assertEquals(1, b.forCaller("ALP (**620)").size());
        assertTrue(b.forCaller("Other (7)").isEmpty());
        assertTrue(b.forCaller(null).isEmpty());
    }

    @Test void urlButtonsKeptWithExplicitStar() {
        CallButtons b = new CallButtons(Arrays.asList("Open | get:http://door/open"), "*");
        assertTrue(b.problems().isEmpty(), "writing '*' out is an explicit opt-in");
        assertEquals(1, b.forCaller("Any (1)").size());
    }

    @Test void skippedButtonDoesNotUseUpSlotOrId() {
        CallButtons b = new CallButtons(
            Arrays.asList("A | url:http://x/1", "B | dtmf:1", "C | info:2"), "");
        assertEquals(2, b.forCaller("X").size());
        assertNull(b.byId("b1"));
        assertNotNull(b.byId("b2"));
    }
}
