#!/usr/bin/env python
"""Quick test runner for invocation service tests."""
import sys
sys.path.insert(0, '/Users/suvethicanvaigunthan/Desktop/repositories/one/backend')

from unittest.mock import MagicMock, patch
from uuid import uuid4
from datetime import datetime, timezone

# Test imports
print("Testing imports...")

try:
    from app.services.invocation_service import ModelInvocationService
    print("  ✓ ModelInvocationService imported")
except Exception as e:
    print(f"  ✗ ModelInvocationService import failed: {e}")
    sys.exit(1)

try:
    from app.schemas.invocation import InvocationOut
    print("  ✓ InvocationOut imported")
except Exception as e:
    print(f"  ✗ InvocationOut import failed: {e}")
    sys.exit(1)

try:
    from app.api.invocation import router
    print("  ✓ invocation router imported")
except Exception as e:
    print(f"  ✗ invocation router import failed: {e}")
    sys.exit(1)

# Test schema
print("\nTesting InvocationOut schema...")

try:
    result = InvocationOut(
        model_config_id=uuid4(),
        provider_id="google-gemini",
        model_id="Gemini 2.5 Flash",
        invocation_id=uuid4(),
        work_request_id=uuid4(),
        status="succeeded",
        response_text="Test response",
        input_token_count=100,
        output_token_count=50,
        total_token_count=150,
        execution_duration_ms=1234,
        error_code=None,
        error_message=None,
        created_at=datetime.now(timezone.utc),
    )
    print(f"  ✓ Schema validation passed")
    print(f"    status: {result.status}")
    print(f"    response_text: {result.response_text}")
except Exception as e:
    print(f"  ✗ Schema validation failed: {e}")
    sys.exit(1)

# Test service instantiation
print("\nTesting ModelInvocationService instantiation...")

try:
    db = MagicMock()
    service = ModelInvocationService(db)
    print("  ✓ Service instantiated successfully")
except Exception as e:
    print(f"  ✗ Service instantiation failed: {e}")
    sys.exit(1)

print("\n" + "="*50)
print("All basic tests passed!")
print("="*50)