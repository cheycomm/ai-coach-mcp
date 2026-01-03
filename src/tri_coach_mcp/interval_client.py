import os
from typing import Any, Dict, List, Optional

import requests
from requests import Response
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

DEFAULT_BASE_URL = "https://intervals.icu"


class IntervalClientError(Exception):
    """Raised when the Interval.icu API responds with a non-success status."""


class IntervalClient:
    """Thin wrapper around Interval.icu HTTP API.

    Notes:
        - Endpoint paths follow public docs; adjust if your deployment differs.
        - All methods are best-effort and raise IntervalClientError on non-2xx.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        athlete_id: Optional[str] = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        self.base_url = (base_url or os.getenv("INTERVALS_BASE_URL") or DEFAULT_BASE_URL).rstrip(
            "/"
        )
        self.api_key = api_key or os.getenv("INTERVALS_API_KEY")
        self.athlete_id = athlete_id or os.getenv("INTERVALS_ATHLETE_ID")
        self.timeout_seconds = timeout_seconds
        if not self.api_key:
            raise ValueError("INTERVALS_API_KEY is required")
        if not self.athlete_id:
            raise ValueError("INTERVALS_ATHLETE_ID is required")
        self.session = requests.Session()
        self.session.headers.update(
            {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        )

    # --- low-level HTTP -------------------------------------------------
    @retry(
        wait=wait_exponential(multiplier=0.5, min=0.5, max=8),
        stop=stop_after_attempt(3),
        retry=retry_if_exception_type((IntervalClientError, requests.RequestException)),
    )
    def _request(
        self, method: str, path: str, params: Optional[Dict[str, Any]] = None, json: Any = None
    ) -> Response:
        url = f"{self.base_url}{path}"
        resp = self.session.request(
            method=method.upper(),
            url=url,
            params=params,
            json=json,
            timeout=self.timeout_seconds,
        )
        if resp.status_code == 429:
            raise IntervalClientError(f"429 rate limited: {resp.text}")
        if not resp.ok:
            raise IntervalClientError(f"{resp.status_code} {resp.text}")
        return resp

    # --- reads ----------------------------------------------------------
    def get_athlete_profile(self) -> Dict[str, Any]:
        path = f"/api/v1/athlete/{self.athlete_id}"
        return self._request("GET", path).json()

    def get_race_calendar(self) -> List[Dict[str, Any]]:
        path = f"/api/v1/athlete/{self.athlete_id}/events"
        return self._request("GET", path).json()

    def get_training_history(self, start_date_iso: str, end_date_iso: str) -> List[Dict[str, Any]]:
        """Returns completed activities between dates (inclusive)."""
        path = f"/api/v1/athlete/{self.athlete_id}/activities"
        params = {"start": start_date_iso, "end": end_date_iso}
        return self._request("GET", path, params=params).json()

    def get_daily_wellness(self, date_iso: str) -> Dict[str, Any]:
        path = f"/api/v1/athlete/{self.athlete_id}/wellness/{date_iso}"
        return self._request("GET", path).json()

    def list_planned_workouts(self, start_date_iso: str, end_date_iso: str) -> List[Dict[str, Any]]:
        """Fetch planned workouts; endpoint may vary by deployment."""
        path = f"/api/v1/athlete/{self.athlete_id}/planned_workouts"
        params = {"start": start_date_iso, "end": end_date_iso}
        return self._request("GET", path, params=params).json()

    # --- writes ---------------------------------------------------------
    def create_planned_workout(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Create a planned workout on the Interval.icu calendar."""
        path = f"/api/v1/athlete/{self.athlete_id}/planned_workouts"
        return self._request("POST", path, json=payload).json()

    def update_planned_workout(self, interval_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Update an existing planned workout."""
        path = f"/api/v1/athlete/{self.athlete_id}/planned_workouts/{interval_id}"
        return self._request("PUT", path, json=payload).json()

    def attach_note_to_activity(self, interval_activity_id: str, note: str) -> Dict[str, Any]:
        """Best-effort helper to append a note to an activity."""
        path = f"/api/v1/activities/{interval_activity_id}/notes"
        return self._request("POST", path, json={"note": note}).json()

    def check_auth(self) -> bool:
        try:
            self.get_athlete_profile()
            return True
        except Exception:
            return False


def build_client() -> IntervalClient:
    """Factory using environment variables."""
    return IntervalClient()

