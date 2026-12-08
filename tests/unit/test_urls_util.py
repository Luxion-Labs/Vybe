import pytest
from datetime import datetime, timezone, timedelta
from backend.app.utils.urls import normalize_url, parse_expiration
from backend.app.config import ValidationError


class TestNormalizeUrl:
    def test_valid_http_url(self):
        result = normalize_url("http://example.com")
        assert result == "http://example.com"

    def test_valid_https_url(self):
        result = normalize_url("https://example.com/path")
        assert result == "https://example.com/path"

    def test_url_with_query_params(self):
        result = normalize_url("https://example.com/search?q=test")
        assert result == "https://example.com/search?q=test"

    def test_empty_url(self):
        with pytest.raises(ValidationError, match="url is required"):
            normalize_url("")

    def test_whitespace_only_url(self):
        with pytest.raises(ValidationError, match="url is required"):
            normalize_url("   ")

    def test_non_string_url(self):
        with pytest.raises(ValidationError, match="url is required"):
            normalize_url(None)

    def test_url_too_long(self):
        long_url = "https://example.com/" + "a" * 3000
        with pytest.raises(ValidationError, match="url must be at most"):
            normalize_url(long_url)

    def test_url_without_scheme(self):
        with pytest.raises(ValidationError, match="url must start with http"):
            normalize_url("ftp://example.com")

    def test_url_without_hostname(self):
        with pytest.raises(ValidationError, match="url must include a valid hostname"):
            normalize_url("https://")

    def test_url_with_whitespace_trimmed(self):
        result = normalize_url("  https://example.com  ")
        assert result == "https://example.com"

    def test_url_rejects_localhost(self):
        with pytest.raises(ValidationError, match="restricted internal domain"):
            normalize_url("https://localhost/internal")

    def test_url_rejects_private_ip_ranges(self):
        with pytest.raises(ValidationError, match="restricted internal IP address"):
            normalize_url("https://10.0.0.1/private")

        with pytest.raises(ValidationError, match="restricted internal IP address"):
            normalize_url("https://192.168.1.20/private")

        with pytest.raises(ValidationError, match="restricted internal IP address"):
            normalize_url("https://172.16.10.20/private")

    def test_url_allows_non_numeric_172_hostnames(self):
        result = normalize_url("https://172.example.com/path")
        assert result == "https://172.example.com/path"


    @pytest.mark.parametrize("url", [
        "http://127.0.0.2/",                    # the whole 127.0.0.0/8 range is loopback
        "http://user@127.0.0.1/",               # userinfo used to hide the host from netloc.split(":")
        "http://user:pw@10.0.0.1:8080/",
        "http://[::1]/",                        # bracketed IPv6 loopback
        "http://[::ffff:127.0.0.1]/",           # IPv4-mapped IPv6 loopback
        "http://[fd00::1]/",                    # IPv6 unique local
        "http://2130706433/",                   # 127.0.0.1 as one integer
        "http://0x7f.1/",                       # 127.0.0.1 in a legacy hex/short form
        "http://0177.0.0.1/",                   # 127.0.0.1 with an octal first octet
        "http://0.0.0.0/",
        "http://100.64.0.1/",                   # shared address space (RFC 6598)
        "http://169.254.169.254/latest/meta-data/",
        "http://172.31.255.255/",
    ])
    def test_url_rejects_internal_ip_literals_in_any_spelling(self, url):
        with pytest.raises(ValidationError, match="restricted internal IP address"):
            normalize_url(url)

    @pytest.mark.parametrize("url", [
        "http://LOCALHOST/",
        "http://localhost./",                   # trailing dot is the same name
        "http://api.localhost:3000/",           # *.localhost resolves to loopback (RFC 6761)
    ])
    def test_url_rejects_localhost_names(self, url):
        with pytest.raises(ValidationError, match="restricted internal domain"):
            normalize_url(url)

    def test_url_rejects_links_back_to_the_shortener(self):
        with pytest.raises(ValidationError, match="points back to this service"):
            normalize_url("https://VYBE.example/abc123", self_host="vybe.example")

    def test_url_allows_other_hosts_when_self_host_is_set(self):
        assert normalize_url("https://example.com/", self_host="vybe.example") == "https://example.com/"

    @pytest.mark.parametrize("url", [
        "https://8.8.8.8/",
        "https://[2606:4700:4700::1111]/",
        "https://example.com:8443/path",
        "https://172.32.0.1/",                  # just outside 172.16.0.0/12
    ])
    def test_url_allows_public_hosts(self, url):
        assert normalize_url(url) == url

    def test_url_with_invalid_port_is_rejected(self):
        with pytest.raises(ValidationError, match="valid hostname"):
            normalize_url("http://example.com:99999/")


class TestParseExpiration:
    def test_none_expiration(self):
        result = parse_expiration(None)
        assert result is None

    def test_empty_string_expiration(self):
        result = parse_expiration("")
        assert result is None

    def test_valid_iso_datetime(self):
        future_time = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        result = parse_expiration(future_time)
        assert result is not None
        assert result.tzinfo is not None

    def test_datetime_with_z_suffix(self):
        future_time = (datetime.now(timezone.utc) + timedelta(days=1)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        result = parse_expiration(future_time)
        assert result is not None

    def test_invalid_datetime_format(self):
        with pytest.raises(
            ValidationError, match="expires_at must be a valid ISO 8601 datetime"
        ):
            parse_expiration("not-a-date")

    def test_past_datetime(self):
        past_time = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        with pytest.raises(ValidationError, match="expires_at must be in the future"):
            parse_expiration(past_time)

    def test_naive_datetime_gets_utc(self):
        future_time = (datetime.now(timezone.utc) + timedelta(days=1)).strftime(
            "%Y-%m-%dT%H:%M:%S"
        )
        result = parse_expiration(future_time)
        assert result is not None
        assert result.tzinfo is not None
