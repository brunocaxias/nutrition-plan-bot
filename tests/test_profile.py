def test_profile_service_validates_and_formats_updates() -> None:
    from nutrition_plan_bot.application.profile import ProfileService, format_profile
    from nutrition_plan_bot.domain.chat_context import UserProfile

    class Store:
        def __init__(self):
            self.profile = UserProfile()

        def get_profile(self):
            return self.profile

        def save_profile(self, profile):
            self.profile = profile
            return profile

    profile = ProfileService(Store()).update(
        "weight_kg=80; body_fat_pct=18; preferences=menos ultraprocessados"
    )

    assert profile.weight_kg == "80"
    assert "menos ultraprocessados" in format_profile(profile)
