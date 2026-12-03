"""
Small-cap screener (plan section 8): remove traps with hard filters, then rank the survivors on independent
signal families and keep only stocks where several agree. Calculation only; no AI.

    from app.quant.screen.run import run_screen
    from app.quant.screen import report
    result = run_screen()            # NSE Nifty Smallcap 250 by default
    folder = report.write(result)    # results.json, report.md, charts/*.png
"""
