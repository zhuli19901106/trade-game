"""Research data layer: historical-constituent universe panels + factor engine.

Kept separate from the real-time situation services: these modules work on
point-in-time-ish daily panels stored under ``<data_dir>/research`` and never
place orders or produce forecasts.
"""
