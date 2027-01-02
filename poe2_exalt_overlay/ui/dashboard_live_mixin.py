"""Modular live-alert, news ticker, and reduced-motion mixin for DashboardWindow."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QWidget

from ..i18n import t
from .theme import set_widget_state

if TYPE_CHECKING:
    from ..news_client import NewsFeedSnapshot, ServerNotice


class DashboardLiveAlertMixin:
    """Encapsulates dashboard news banner updates, live drop alert pulses, and reduced-motion state."""

    def set_news_snapshot(self, snapshot: NewsFeedSnapshot | None) -> None:
        if hasattr(self, "news_ticker"):
            self.news_ticker.set_news_snapshot(snapshot)

    def set_server_notice(self, notice: ServerNotice | None) -> None:
        if hasattr(self, "news_ticker"):
            self.news_ticker.set_server_notice(notice)

    @staticmethod
    def _set_widget_alert_props(widget: QWidget, state: str, pulse: str) -> None:
        set_widget_state(widget, alertState=state, alertPulse=pulse)

    def _refresh_live_alert_controls(self) -> None:
        active = self._live_active_count
        unread = self._live_unread_count
        pulse = "on" if (unread > 0 and self._live_alert_pulse_on) else "off"
        if hasattr(self, "live_alert_btn"):
            if unread > 0:
                self.live_alert_btn.setText(t("dock.live.unread", count=unread))
                self.live_alert_btn.setToolTip(t("dock.live.tip_unread", count=unread))
                self._set_widget_alert_props(self.live_alert_btn, "unread", pulse)
                self.live_alert_btn.show()
            elif active > 0:
                self.live_alert_btn.setText(t("dock.live.active", count=active))
                self.live_alert_btn.setToolTip(t("dock.live.tip_active", count=active))
                self._set_widget_alert_props(self.live_alert_btn, "active", "off")
                self.live_alert_btn.show()
            else:
                self._set_widget_alert_props(self.live_alert_btn, "none", "off")
                self.live_alert_btn.hide()

        if hasattr(self, "open_live_market_btn"):
            if unread > 0:
                self.open_live_market_btn.setText(
                    f"{t('live.flt.open_studio')} ({unread}!)"
                )
                self.open_live_market_btn.setToolTip(t("dock.live.tip_unread", count=unread))
                self._set_widget_alert_props(self.open_live_market_btn, "unread", pulse)
            else:
                self.open_live_market_btn.setText(t("live.flt.open_studio"))
                self.open_live_market_btn.setToolTip(t("live.flt.open_studio_tip"))
                self._set_widget_alert_props(self.open_live_market_btn, "none", "off")

    def set_reduced_motion(self, enabled: bool) -> None:
        self._reduced_motion = bool(enabled)
        if hasattr(self, "news_ticker"):
            self.news_ticker.set_reduced_motion(self._reduced_motion)
        if self._reduced_motion:
            if self._live_alert_timer.isActive():
                self._live_alert_timer.stop()
            self._live_alert_pulse_on = self._live_unread_count > 0
            self._refresh_live_alert_controls()
        elif self._live_unread_count > 0 and self.isVisible() and not self._live_alert_timer.isActive():
            self._live_alert_timer.start()

    def _on_live_alert_pulse_tick(self) -> None:
        if self._live_unread_count <= 0 or self._reduced_motion:
            if self._live_unread_count <= 0:
                self.stop_live_alert_flash()
            elif self._live_alert_timer.isActive():
                self._live_alert_timer.stop()
            return
        self._live_alert_pulse_on = not self._live_alert_pulse_on
        self._refresh_live_alert_controls()

    def stop_live_alert_flash(self) -> None:
        if self._live_alert_timer.isActive():
            self._live_alert_timer.stop()
        self._live_alert_pulse_on = False
        self._refresh_live_alert_controls()

    def set_live_alert_status(
        self,
        active_count: int,
        unread_count: int,
        latest_listing: object | None = None,
    ) -> None:
        self._live_active_count = max(0, int(active_count or 0))
        self._live_unread_count = max(0, int(unread_count or 0))
        self._live_latest_listing = latest_listing
        if self._live_unread_count > 0:
            self._live_alert_pulse_on = True
            if not self._reduced_motion and not self._live_alert_timer.isActive():
                self._live_alert_timer.start()
            elif self._reduced_motion and self._live_alert_timer.isActive():
                self._live_alert_timer.stop()
        else:
            if self._live_alert_timer.isActive():
                self._live_alert_timer.stop()
            self._live_alert_pulse_on = False
        self._refresh_live_alert_controls()
