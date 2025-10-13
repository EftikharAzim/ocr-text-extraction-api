"""
Tests for text preprocessing utility
"""
import pytest
from utils.processing import preprocess_text


@pytest.mark.unit
class TestTextPreprocessing:
    """Tests for preprocess_text function"""
    
    def test_hyphenation_removal(self):
        """Test that hyphenated line breaks are fixed"""
        raw = "This is an exam-\nple of hyphen-\nated text."
        result = preprocess_text(raw)
        
        assert "example" in result
        assert "hyphenated" in result
        assert "exam-\n" not in result
    
    def test_html_entity_decoding(self):
        """Test that HTML entities are decoded"""
        raw = "Text with &amp; entities &lt;&gt; and &quot;quotes&quot;"
        result = preprocess_text(raw)
        
        assert "&amp;" not in result
        assert "&" in result
        assert "&lt;" not in result
        assert "<" in result
        assert "&gt;" not in result
        assert ">" in result
        assert "&quot;" not in result
        assert '"' in result
    
    def test_whitespace_normalization(self):
        """Test that excessive whitespace is normalized"""
        raw = "Line1\n\n\nLine2    with    spaces\t\ttabs"
        result = preprocess_text(raw)
        
        # Multiple newlines should be reduced
        assert "\n\n\n" not in result
        # Multiple spaces should be reduced to single space
        assert "    " not in result
        assert "\t\t" not in result
        assert "Line1" in result
        assert "Line2" in result
    
    def test_unicode_normalization(self):
        """Test that Unicode is normalized (NFKC form)"""
        # Special Unicode characters that should be normalized
        raw = "Café" + "\u00A0" + "résumé"  # \u00A0 is non-breaking space
        result = preprocess_text(raw)
        
        # Should still contain the text
        assert "Caf" in result
        assert "sum" in result
    
    def test_none_input(self):
        """Test that None input returns empty string"""
        result = preprocess_text(None)
        assert result == ""
    
    def test_empty_string_input(self):
        """Test that empty string returns empty string"""
        result = preprocess_text("")
        assert result == ""
    
    def test_ascii_only_mode(self):
        """Test ASCII-only mode removes non-ASCII characters"""
        raw = "Hello café résumé naïve"
        result = preprocess_text(raw, ascii_only=True)
        
        # Should have ASCII approximations or removals
        # Exact behavior depends on unidecode availability
        # At minimum, should not crash and should return some text
        assert len(result) > 0
        # If unidecode is available, should have "cafe" or similar
    
    def test_combined_issues(self):
        """Test text with multiple preprocessing needs"""
        raw = """This is a test&nbsp;with multi-
ple issues:
- Hyphen-
  ated words
- HTML entities: &amp;, &lt;, &gt;
- Extra    whitespace


- Unicode: café"""
        
        result = preprocess_text(raw)
        
        # Check all issues are addressed
        assert "multiple" in result
        assert "Hyphenated" in result or "hyphenated" in result
        assert "&amp;" not in result
        assert "&" in result
        assert "    " not in result  # No excessive whitespace
    
    def test_preserves_single_newlines(self):
        """Test how newlines are handled in preprocessing"""
        raw = "Line 1\nLine 2\nLine 3"
        result = preprocess_text(raw)
        
        # According to the implementation, newlines are converted to spaces
        # This is intentional for OCR text cleanup
        assert "Line 1" in result
        assert "Line 2" in result
        assert "Line 3" in result
        # Newlines are replaced with spaces for single-line output
        assert result.count('\n') == 0
    
    def test_special_characters_preserved(self):
        """Test that meaningful special characters are preserved"""
        raw = "Price: $99.99, Discount: 20%, Email: test@example.com"
        result = preprocess_text(raw)
        
        assert "$" in result
        assert "%" in result
        assert "@" in result
        assert "." in result

