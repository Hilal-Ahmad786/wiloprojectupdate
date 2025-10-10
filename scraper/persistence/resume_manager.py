"""
Resume Manager - Handles checkpoint/resume state for crash recovery
"""
import os
import json
import time
from utils.logger import get_logger


class ResumeManager:
    """Manages resume state for scraping operations"""
    
    def __init__(self, resume_path="logs/.wilo_resume.json"):
        self.resume_path = resume_path
        self.logger = get_logger(__name__)
        self._state = self._load_state()
    
    def _load_state(self) -> dict:
        """Load resume state from file"""
        try:
            if os.path.exists(self.resume_path):
                with open(self.resume_path, "r", encoding="utf-8") as f:
                    state = json.load(f)
                    self.logger.info(f"📂 Loaded resume state: {state.get('phase', 'unknown')}")
                    return state
        except Exception as e:
            self.logger.warning(f"Could not load resume state: {e}")
        return {}
    
    def save_state(self, **kwargs):
        """Save resume state"""
        state = {
            **kwargs,
            "ts": time.time()
        }
        try:
            os.makedirs(os.path.dirname(self.resume_path) or ".", exist_ok=True)
            with open(self.resume_path, "w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
            self._state = state
            self.logger.debug(
                f"📝 Saved state: phase={state.get('phase')}, "
                f"filter={state.get('applied_filter', 'none')}"
            )
        except Exception as e:
            self.logger.warning(f"Could not save resume state: {e}")
    
    def clear_state(self):
        """Clear resume state"""
        self._state = {}
        try:
            if os.path.exists(self.resume_path):
                os.remove(self.resume_path)
                self.logger.info("🗑️  Resume state cleared")
        except Exception as e:
            self.logger.warning(f"Could not clear resume state: {e}")
    
    def get_state(self, key: str, default=None):
        """Get specific state value"""
        return self._state.get(key, default)
    
    def get_full_state(self) -> dict:
        """Get complete state dictionary"""
        return self._state.copy()
    
    def should_resume(self, phase: str) -> bool:
        """Check if should resume from specific phase"""
        return self._state.get('phase') == phase