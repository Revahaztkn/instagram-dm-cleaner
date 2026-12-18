"""Stable codes. The frontend owns all wording; the backend only sends codes."""
from __future__ import annotations

from typing import Any

# Every code that can reach the UI as an error or a log line. A test checks that
# each one has a Turkish and an English translation.
ERROR_CODES = {
    "browser_not_installed", "browser_launch_failed", "browser_not_connected", "browser_closed",
    "login_required", "challenge_required", "captcha_required", "rate_limited",
    "network_error", "interface_changed", "unsupported_language", "unexpected_dialog",
    "conversation_not_found", "conversation_mismatch", "conversation_not_selected",
    "thread_changed", "job_running", "no_job", "no_analysis", "nothing_eligible",
    "history_changed", "confirmation_invalid", "too_many_failures", "database_error",
    "validation_error", "forbidden", "internal_error",
}
LOG_CODES = {
    "app_started", "db_recovered", "sessions_interrupted", "browser_connected", "browser_disconnected",
    "logged_in", "login_waiting", "discovery_started", "discovery_finished",
    "conversation_selected", "conversation_duplicate_name", "analysis_started", "analysis_finished",
    "history_complete", "history_incomplete", "cleanup_started", "cleanup_finished",
    "message_unsent", "message_verified", "message_failed", "message_skipped", "targets_not_found",
    "job_paused", "job_resumed", "job_stopped", "job_failed", "limit_reached", "settings_saved",
    "history_cleared",
}
# Why a message is not (or was not) unsent.
REASON_CODES = {
    "incoming", "ambiguous_owner", "unknown_content", "no_unsend_option",
    "options_not_found", "menu_not_opened", "still_present", "unverified", "row_lost", "cancelled",
    "content_changed",
}
# Why history could not be fully inspected.
INCOMPLETE_CODES = {"gap", "load_stalled", "top_unconfirmed", "stopped", "error"}


class AppError(Exception):
    def __init__(self, code: str, status: int = 409, **params: Any) -> None:
        assert code in ERROR_CODES, code
        super().__init__(code)
        self.code, self.status, self.params = code, status, params


class StopRequested(Exception):
    """The user pressed Stop."""
