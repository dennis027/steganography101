def test_tests_run_with_test_settings(settings):
    """pytest.ini forces --ds; the container's DJANGO_SETTINGS_MODULE=dev must not leak in."""
    assert settings.SETTINGS_MODULE == "config.settings.test"
    assert "locmem" in settings.CACHES["default"]["BACKEND"]
