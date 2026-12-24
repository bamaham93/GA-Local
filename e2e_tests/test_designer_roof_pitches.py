import pytest


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    ("style_id", "pitch"),
    [
        ("a-frame", 5 / 12),
        ("a-frame-garage", 5 / 12),
        ("cape-cod", 6 / 12),
        ("cape-cod-garage", 6 / 12),
        ("classic", 8 / 12),
        ("classic-garage", 8 / 12),
    ],
)
def test_designer_gable_roof_pitches(page, live_server, style_id, pitch):
    page.goto(live_server.url + "/designer/")
    profiles = page.evaluate(
        """async (styleId) => {
            const { STYLES } = await import("/static/shed_designer/data.js");
            const { roofProfile } = await import("/static/shed_designer/geometry.js");
            const style = STYLES.find(s => s.id === styleId);
            return [6, 8, 10, 12].flatMap(width =>
                [6, 7, 9].map(height => ({
                    width,
                    height,
                    points: roofProfile(style.profile, width, height),
                }))
            );
        }""",
        style_id,
    )

    for profile in profiles:
        half = profile["width"] / 2
        height = profile["height"]
        back, ridge, front = profile["points"]
        assert back == [-half, height]
        assert front == [half, height]
        assert ridge[0] == 0
        assert (ridge[1] - back[1]) / half == pytest.approx(pitch)
        assert (ridge[1] - front[1]) / half == pytest.approx(pitch)
