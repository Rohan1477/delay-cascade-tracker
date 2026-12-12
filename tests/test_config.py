from pipeline import config


def test_ground_time_limits_are_ordered():
    assert 0 < config.MIN_GROUND_MIN < config.MAX_GROUND_MIN


def test_download_url_names_the_configured_month():
    url = config.BTS_URL.format(year=config.YEAR, month=config.MONTH)
    assert url.endswith("_1987_present_2026_9.zip")
