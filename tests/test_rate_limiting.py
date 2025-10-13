"""
Unit tests for rate limiting functionality
Note: Rate limit tests are marked as 'slow' and may be flaky due to timing.
"""
import pytest


@pytest.mark.unit
class TestRateLimiting:
    """Tests for rate limiting functionality using slowapi (10 requests/minute per IP)"""
    
    def test_rate_limit_not_exceeded(self, client, image_bytes_factory):
        """Test that requests within rate limit succeed"""
        image_bytes = image_bytes_factory("JPEG", size=(100, 100))
        files = {"image": ("test.jpg", image_bytes, "image/jpeg")}
        
        # Make a single request (should succeed or fail with 500/400, but not 429)
        response = client.post("/extract-text", files=files)
        
        # Should not be rate limited
        assert response.status_code != 429, "Single request should not be rate limited"
        assert response.status_code in [200, 400, 500], f"Expected valid status code, got {response.status_code}"
    
    @pytest.mark.slow
    def test_rate_limit_exceeded(self, client, image_bytes_factory):
        """Test that exceeding rate limit returns 429"""
        image_bytes = image_bytes_factory("JPEG", size=(50, 50))
        
        # Make 11 requests rapidly (limit is 10/minute)
        responses = []
        for i in range(11):
            files = {"image": (f"test{i}.jpg", image_bytes, "image/jpeg")}
            response = client.post("/extract-text", files=files)
            responses.append(response)
        
        # At least one should be rate limited
        status_codes = [r.status_code for r in responses]
        assert 429 in status_codes, f"Expected at least one 429 (rate limit), got {status_codes}"
    
    @pytest.mark.slow
    def test_rate_limit_boundary(self, client, image_bytes_factory):
        """Test rate limit boundary (10th request succeeds, 11th is rate limited)"""
        image_bytes = image_bytes_factory("JPEG", size=(50, 50))
        
        # Make exactly 11 requests to test the boundary
        responses = []
        for i in range(11):
            files = {"image": (f"test{i}.jpg", image_bytes, "image/jpeg")}
            response = client.post("/extract-text", files=files)
            responses.append(response.status_code)
        
        # 11th request should be rate limited
        assert responses[10] == 429, f"Expected 429 on 11th request, got {responses[10]}"
    
    def test_health_endpoint_not_rate_limited(self, client):
        """Test that health check endpoint is not rate limited"""
        # Make multiple health check requests (more than rate limit)
        for _ in range(15):
            response = client.get("/")
            assert response.status_code == 200, "Health check should always return 200"
            data = response.json()
            assert data.get("status") == "healthy", "Health check should return healthy status"

