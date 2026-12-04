"""Full pipeline: schemes -> NAV history -> TER -> Nifty TRI -> metrics -> documents."""
from __future__ import annotations

import argparse
import logging

from fundsense.ingest import amfi_nav_history, amfi_schemes, amfi_ter, documents, nifty
from fundsense.metrics.service import refresh_fund_metrics

log = logging.getLogger("fundsense.ingest")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--nav-source", choices=["amfi", "mfapi"], default="amfi")
    ap.add_argument("--skip-docs", action="store_true")
    ap.add_argument("--full", action="store_true")
    a = ap.parse_args()
    from fundsense.migrate import migrate
    migrate()
    amfi_schemes.run()
    try:
        amfi_nav_history.run(a.nav_source, full=a.full)
    except Exception as e:
        if a.nav_source != "amfi":
            raise
        log.error("AMFI NAV history failed (%s); falling back to mfapi.in mirror", e)
        amfi_nav_history.run("mfapi", full=a.full)
    amfi_ter.run()
    nifty.run(full=a.full)
    refresh_fund_metrics()
    if not a.skip_docs:
        documents.run(do_download=True)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    main()
