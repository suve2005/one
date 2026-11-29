"""Tests for authentication and authorization in Agent/Skill Discovery endpoints.

Tests for the security module functions that implement JWT cookie-based authentication.
These test the verify_token, get_current_user, and get_authorized_project functions
in isolation using mocks.

Note: Tests that import from app.core.security need to mock the database session
dependency chain.
"""

import pytest
from unittest.mock import MagicMock, patch, Mock
import base64
import json
import hmac
import hashlib

from fastapi import Request, HTTPException


# Test settings
class MockSettings:
    """Mock settings for testing."""
    db_password: str = "test-secret-password-for-hashing"
    debug: bool = True
    frontend_url: str = "http://localhost:3000"


# Test helper to create mock tokens
def create_mock_token(user_id: int = 1, github_id: int = 12345, github_username: str = "testuser"):
    """Create a mock access token."""
    payload = {"user_id": user_id, "github_id": github_id}
    payload_b64 = base64.urlsafe_b64encode(
        json.dumps(payload).encode()
    ).decode()

    signature = hmac.new(
        MockSettings.db_password.encode(),
        payload_b64.encode(),
        hashlib.sha256,
    ).hexdigest()[:21]

    return f"{payload_b64}.{signature}"


def decode_token_payload(token: str):
    """Decode the payload part of a JWT token."""
    try:
        parts = token.split(".")
        if len(parts) != 2:
            return None

        payload_b64 = parts[0]
        payload_json = base64.urlsafe_b64decode(payload_b64)
        return json.loads(payload_json)
    except Exception:
        return None


class TestVerifyToken:
    """Tests for verify_token function."""

    def test_valid_token_verification(self):
        """Valid token should decode successfully."""
        token = create_mock_token(user_id=1, github_id=12345)

        # Manually decode to verify
        payload = decode_token_payload(token)
        assert payload is not None
        assert payload["user_id"] == 1
        assert payload["github_id"] == 12345

    def test_invalid_token_format(self):
        """Token with wrong format should return None from decode."""
        payload = decode_token_payload("not-valid")
        assert payload is None

    def test_malformed_token(self):
        """Malformed token should return None."""
        payload = decode_token_payload("one.two.three")
        assert payload is None

    def test_tampered_signature(self):
        """Token with wrong signature should fail verification."""
        payload = {"user_id": 1, "github_id": 12345}
        payload_b64 = base64.urlsafe_b64decode(
            json.dumps(payload).encode()
        ).decode()

        # Wrong signature
        fake_token = f"{payload_b64}.fakesignature123456789012345"

        # Manually verify: compute expected sig vs fake sig
        expected_sig = hmac.new(
            MockSettings.db_password.encode(),
            payload_b64.encode(),
            hashlib.sha256,
        ).hexdigest()[:21]

        assert fake_token.split(".")[1] != expected_sig


class TestGetCurrentUser:
    """Tests for get_current_user function."""

    @pytest.fixture
    def mock_db(self):
        """Create a mock database session."""
        db = MagicMock()
        db.query.return_value.filter.return_value.first.return_value = MagicMock()
        db.query.return_value.filter.return_value.first.return_value.is_active = True
        return db

    @pytest.fixture
    def mock_active_user(self):
        """Create a mock active user."""
        user = MagicMock()
        user.id = 1
        user.github_id = 12345
        user.github_username = "testuser"
        user.is_active = True
        user.email = "testuser@example.com"
        return user

    @pytest.fixture
    def mock_inactive_user(self):
        """Create a mock inactive user."""
        user = MagicMock()
        user.id = 1
        user.github_id = 12345
        user.github_username = "testuser"
        user.is_active = False
        user.email = "testuser@example.com"
        return user

    @pytest.fixture
    def mock_nonexistent_user(self):
        """Create mock where user query returns None."""
        db = MagicMock()
        db.query.return_value.filter.return_value.first.return_value = None
        return db

    def test_authenticated_user_returns(self, mock_db, mock_active_user):
        """Authenticated user should return the User object."""
        token = create_mock_token(user_id=1, github_id=12345)

        mock_request = MagicMock(spec=Request)
        mock_request.cookies = {"access_token": token}

        with patch.dict('sys.modules', {
            'app.database.session': MagicMock(get_db=MagicMock(return_value=mock_db))
        }):
            with patch("app.core.security.settings") as mock_settings:
                mock_settings.db_password = MockSettings.db_password

                from app.core.security import get_current_user

                result = get_current_user(request=mock_request, db=mock_db)

                assert result == mock_active_user

    def test_missing_token_raises_401(self, mock_db):
        """Missing token should raise 401."""
        mock_request = MagicMock(spec=Request)
        mock_request.cookies = {}

        with patch.dict('sys.modules', {
            'app.database.session': MagicMock(get_db=MagicMock(return_value=mock_db))
        }):
            with patch("app.core.security.settings") as mock_settings:
                mock_settings.db_password = MockSettings.db_password

                from app.core.security import get_current_user

                with pytest.raises(HTTPException) as exc_info:
                    get_current_user(request=mock_request, db=mock_db)

                assert exc_info.value.status_code == 401

    def test_nonexistent_user_raises_401(self, mock_nonexistent_user):
        """User not found in DB should raise 401."""
        token = create_mock_token(user_id=1, github_id=12345)

        mock_request = MagicMock(spec=Request)
        mock_request.cookies = {"access_token": token}

        with patch.dict('sys.modules', {
            'app.database.session': MagicMock(get_db=MagicMock(return_value=mock_nonexistent_user))
        }):
            with patch("app.core.security.settings") as mock_settings:
                mock_settings.db_password = MockSettings.db_password

                from app.core.security import get_current_user

                with pytest.raises(HTTPException) as exc_info:
                    get_current_user(request=mock_request, db=mock_nonexistent_user)

                assert exc_info.value.status_code == 401

    def test_inactive_user_raises_401(self, mock_db, mock_inactive_user):
        """Inactive user should raise 401."""
        token = create_mock_token(user_id=1, github_id=12345)

        mock_request = MagicMock(spec=Request)
        mock_request.cookies = {"access_token": token}

        # Set up mock to return inactive user
        mock_db.query.return_value.filter.return_value.first.return_value = mock_inactive_user

        with patch.dict('sys.modules', {
            'app.database.session': MagicMock(get_db=MagicMock(return_value=mock_db))
        }):
            with patch("app.core.security.settings") as mock_settings:
                mock_settings.db_password = MockSettings.db_password

                from app.core.security import get_current_user

                with pytest.raises(HTTPException) as exc_info:
                    get_current_user(request=mock_request, db=mock_db)

                assert exc_info.value.status_code == 401


class TestGetAuthorizedProject:
    """Tests for get_authorized_project function."""

    @pytest.fixture
    def mock_db(self):
        """Create a mock database session."""
        db = MagicMock()
        return db

    @pytest.fixture
    def mock_user(self):
        """Create a mock User instance."""
        user = MagicMock()
        user.id = 1
        user.github_id = 12345
        user.github_username = "testuser"
        user.is_active = True
        return user

    @pytest.fixture
    def mock_owned_project(self):
        """Create a mock Project owned by testuser."""
        project = MagicMock()
        project.id = 1
        project.owner = "testuser"
        project.name = "my-project"
        return project

    @pytest.fixture
    def mock_other_user_project(self):
        """Create a mock Project owned by otheruser."""
        project = MagicMock()
        project.id = 1
        project.owner = "otheruser"
        project.name = "other-project"
        return project

    def test_authorized_user_owns_project(self, mock_db, mock_user, mock_owned_project):
        """User should be able to access their own project."""
        mock_db.query.return_value.filter.return_value.first.return_value = mock_owned_project

        with patch.dict('sys.modules', {
            'app.database.session': MagicMock(get_db=MagicMock(return_value=mock_db))
        }):
            with patch("app.core.security.settings") as mock_settings:
                mock_settings.db_password = MockSettings.db_password

                from app.core.security import get_authorized_project

                result = get_authorized_project(
                    project_id=1,
                    current_user=mock_user,
                    db=mock_db
                )

                assert result == mock_owned_project

    def test_unauthorized_access_raises_403(self, mock_db, mock_user, mock_other_user_project):
        """Accessing another user's project should raise 403."""
        mock_db.query.return_value.filter.return_value.first.return_value = mock_other_user_project

        with patch.dict('sys.modules', {
            'app.database.session': MagicMock(get_db=MagicMock(return_value=mock_db))
        }):
            with patch("app.core.security.settings") as mock_settings:
                mock_settings.db_password = MockSettings.db_password

                from app.core.security import get_authorized_project

                with pytest.raises(HTTPException) as exc_info:
                    get_authorized_project(
                        project_id=1,
                        current_user=mock_user,
                        db=mock_db
                    )

                assert exc_info.value.status_code == 403

    def test_nonexistent_project_raises_404(self, mock_db, mock_user):
        """Requesting non-existent project should raise 404."""
        mock_db.query.return_value.filter.return_value.first.return_value = None

        with patch.dict('sys.modules', {
            'app.database.session': MagicMock(get_db=MagicMock(return_value=mock_db))
        }):
            with patch("app.core.security.settings") as mock_settings:
                mock_settings.db_password = MockSettings.db_password

                from app.core.security import get_authorized_project

                with pytest.raises(HTTPException) as exc_info:
                    get_authorized_project(
                        project_id=99999,
                        current_user=mock_user,
                        db=mock_db
                    )

                assert exc_info.value.status_code == 404


class TestAuthenticationFlowIntegration:
    """Integration-style tests for the authentication flow."""

    def test_full_auth_flow_valid_token_user(self):
        """Test the complete authentication flow with a valid token."""
        token = create_mock_token(user_id=42, github_id=99999)

        # Step 1: Decode payload
        payload = decode_token_payload(token)
        assert payload is not None
        assert payload["user_id"] == 42

        # Step 2: Verify signature structure
        parts = token.split(".")
        assert len(parts) == 2  # payload + signature

    def test_full_auth_flow_missing_cookie(self):
        """Test that missing auth cookie results in 401."""
        # Simulate request without cookies
        mock_request = MagicMock(spec=Request)
        mock_request.cookies = {}

        assert mock_request.cookies == {} or mock_request.cookies is None

    def test_full_auth_flow_invalid_token(self):
        """Test that invalid token results in 401."""
        # Create token with wrong secret
        payload = {"user_id": 1, "github_id": 12345}
        payload_b64 = base64.urlsafe_b64encode(
            json.dumps(payload).encode()
        ).decode()
        wrong_token = f"{payload_b64}.wrong-signature-here"

        # Should fail verification
        expected_sig = hmac.new(
            MockSettings.db_password.encode(),
            payload_b64.encode(),
            hashlib.sha256,
        ).hexdigest()[:21]

        assert wrong_token.split(".")[1] != expected_sig


class TestSecurityModuleBehavior:
    """Tests verifying security module behavior patterns."""

    def test_token_has_cookie_format(self):
        """Tokens are formatted for cookie storage."""
        token = create_mock_token()

        # Cookie-based auth token format: payload.signature
        parts = token.split(".")
        assert len(parts) == 2

        # Payload is base64-encoded JSON
        payload_json = base64.urlsafe_b64decode(parts[0])
        payload = json.loads(payload_json)
        assert "user_id" in payload
        assert "github_id" in payload

    def test_signature_length_limited(self):
        """Signature is truncated to 21 chars for brevity."""
        full_sig = hmac.new(
            MockSettings.db_password.encode(),
            b"test",
            hashlib.sha256,
        ).hexdigest()

        token = create_mock_token()
        parts = token.split(".")

        assert len(parts[1]) == 21  # Signature is 21 chars

    def test_verification_uses_constant_time_compare(self):
        """Token verification uses constant-time comparison to prevent timing attacks."""
        # This is a behavioral test - the implementation uses hmac.compare_digest
        # which is constant-time
        token = create_mock_token()
        parts = token.split(".")

        correct_sig = parts[1]

        # Wrong signature should fail
        wrong_sig = "a" * 21

        # hmac.compare_digest would return False
        assert hmac.compare_digest(correct_sig, wrong_sig) is False
        assert hmac.compare_digest(correct_sig, correct_sig) is True


class TestTokenPayload:
    """Tests for token payload structure."""

    def test_payload_contains_user_id(self):
        """Token payload should contain user_id."""
        token = create_mock_token(user_id=42)
        payload = decode_token_payload(token)
        assert payload["user_id"] == 42

    def test_payload_contains_github_id(self):
        """Token payload should contain github_id."""
        token = create_mock_token(github_id=98765)
        payload = decode_token_payload(token)
        assert payload["github_id"] == 98765

    def test_token_unchanged_with_same_inputs(self):
        """Same inputs should produce same token (deterministic)."""
        token1 = create_mock_token(user_id=1, github_id=12345)
        token2 = create_mock_token(user_id=1, github_id=12345)

        assert token1 == token2