package dev.moggr.launcher

import java.io.File
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test

class KeywordsTest {
    @Test
    fun everyShippedKeywordUsesOnlyTheModelsTokens() {
        val tokens = File("src/main/assets/kws/tokens.txt")
        assumeTrue("the model files are fetched, not in git", tokens.exists())
        val vocab = tokens.readLines().map { it.substringBefore(' ') }.toSet()
        val lines = File("src/main/assets/kws/keywords.txt").readLines().filter { it.isNotBlank() }
        assertTrue(lines.any { it.endsWith("@STOP_ZORO") })
        for (line in lines) assertTrue(line, keywordLineOk(line, vocab))
    }
}
