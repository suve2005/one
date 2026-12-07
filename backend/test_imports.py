#!/usr/bin/env python3
"""Test that all key modules can be imported."""
import sys
import traceback

# Add backend to path
sys.path.insert(0, '/Users/suvethicanvaigunthan/Desktop/repositories/one/backend')

modules_to_test = [
    "app.main",
    "app.api.invocation",
    "app.services.invocation_service",
    "app.schemas.invocation",
]

for module_name in modules_to_test:
    try:
        __import__(module_name)
        print(f"✓ {module_name} imported successfully")
    except Exception as e:
        print(f"✗ {module_name} failed to import:")
        traceback.print_exc()
        sys.exit(1)

print("\nAll imports successful!")