"""Print an access token for the admin onboarded by tests/e2e/smoke.py."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "e2e"))
from baseline_session import login
print(login()[1])
