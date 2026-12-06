"""Public shed designer, sharing CrossCut's existing authentication."""
from django.shortcuts import render
from django.views.decorators.cache import never_cache


@never_cache
def designer(request):
    return render(
        request,
        "shed_designer/designer.html",
        {
            "designer_crosscut_access": (
                request.user.is_authenticated and request.user.groups.exists()
            )
        },
    )
