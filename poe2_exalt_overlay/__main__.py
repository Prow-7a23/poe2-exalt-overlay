"""PoE2 Exalt Overlay ana giriş noktası ve CLI seçenekleri."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import AppConfig
from .economy_client import EconomyClient
from .pricer import PriceChecker
from .samples import SAMPLE_ADEPT_RUNE, SAMPLE_DIVINE_ORB, SAMPLE_RARE_BOW, SAMPLE_UNIQUE_WEAPON
from .stat_matcher import StatMatcher
from .trade_client import Trade2Client


def _run_demo_cli() -> int:
    """Canlı poe.ninja fiyatlarını ve Trade2 sorgu üretimini konsolda test eder."""
    cfg = AppConfig.load()
    econ = EconomyClient()
    matcher = StatMatcher()
    trade = Trade2Client()
    pricer = PriceChecker(cfg, econ, matcher, trade)

    try:
        league = econ.resolve_league(cfg.league)
        rates = econ.get_rates(league)
        print(f"Aktif Lig: {league}")
        print(f"Kur: 1 Divine = {rates.exalted_per_divine:.1f} Exalted | 1 Chaos = {rates.exalted_per_chaos:.1f} Exalted")
        print("-" * 60)

        for title, sample_txt in [
            ("Adept Rune (x5)", SAMPLE_ADEPT_RUNE),
            ("Divine Orb (x3)", SAMPLE_DIVINE_ORB),
            ("Unique Silah", SAMPLE_UNIQUE_WEAPON),
            ("Rare Yay (Q14)", SAMPLE_RARE_BOW),
        ]:
            ctx = pricer.prepare_check(sample_txt)
            print(f"[{title}] Mod={ctx.mode} | Eşya={ctx.item.display_title}")
            if ctx.economy_quote:
                q = ctx.economy_quote
                total = q.exalted_value * ctx.item.stack_size
                print(f"  Birim: {q.exalted_value:.2f} Exalted ({q.divine_value:.3f} Div)")
                if ctx.item.stack_size > 1:
                    print(f"  {ctx.item.stack_size}x Toplam: {total:.2f} Exalted")
            if ctx.item.weapon:
                w = ctx.item.weapon
                print(f"  Silah DPS: Ham={w.total_dps} | Q20={w.total_dps_q20} | pDPS={w.phys_dps} | eDPS={w.ele_dps}")
            enabled_filters = [f.label for f in ctx.filter_rows if f.enabled]
            if enabled_filters:
                print(f"  Aktif Trade2 Filtreleri ({len(enabled_filters)}): {', '.join(enabled_filters[:4])}")
            print(f"  Trade2 URL: {ctx.trade_url[:110]}...")
        return 0
    finally:
        econ.close()
        trade.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PoE2 Exalt Overlay")
    parser.add_argument("--dashboard", action="store_true", help="Kontrol panelini aç")
    parser.add_argument("--demo", action="store_true", help="Örnek eşya ile overlay'i göster")
    parser.add_argument("--demo-cli", action="store_true", help="Terminalde canlı piyasa testi çalıştır")
    parser.add_argument("--check-file", type=str, default="", help="Belirtilen dosyadaki eşya metnini sorgula")
    args = parser.parse_args(argv)

    if args.demo_cli:
        return _run_demo_cli()

    from PySide6.QtWidgets import QApplication
    from .ui.app import PoE2OverlayController

    qt_app = QApplication(sys.argv)
    controller = PoE2OverlayController(qt_app)

    demo_text: str | None = None
    if args.check_file:
        demo_text = Path(args.check_file).read_text(encoding="utf-8")
    elif args.demo:
        demo_text = SAMPLE_RARE_BOW

    show_dash = True if args.dashboard else (False if args.demo or args.check_file else None)
    controller.start(show_dashboard=show_dash, demo_text=demo_text)
    return qt_app.exec()


if __name__ == "__main__":
    sys.exit(main())
