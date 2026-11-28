from django.shortcuts import render
from django.templatetags.static import static
from django.urls import reverse

# Contact details shown in the designer header and help text.
# TODO: confirm the Marietta phone number and sales email; blank values are hidden.
MARIETTA_CONTACT = {
    "location": "Marietta, GA",
    "phone": "",
    "phone_digits": "",
    "email": "",
}


def designer(request):
    """3D designer page.

    Staff (logged in) start designing right away. Anyone else is asked for a
    name and email first. The view is public on purpose (see
    ``LoginRequiredByDefaultMiddleware.public_url_names``); nothing is stored
    on the server yet, so there is no data to protect behind the login.
    """
    user = request.user
    is_staff_user = user.is_authenticated
    config = {
        "staff": is_staff_user,
        "userName": (
            (user.get_full_name() or user.get_username()) if is_staff_user else ""
        ),
        "contact": MARIETTA_CONTACT,
        "logoUrl": static("designer/logo.svg"),
        "loginUrl": reverse("login"),
        "homeUrl": reverse("home"),
    }
    return render(
        request,
        "designer/designer.html",
        {
            "designer_config": config,
            "contact": MARIETTA_CONTACT,
            "is_staff_user": is_staff_user,
        },
    )
