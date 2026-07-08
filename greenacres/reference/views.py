from django.shortcuts import redirect


def index(request):
    return redirect("/wiki/", permanent=True)


def ebms(request):
    return redirect("/wiki/ebms/", permanent=True)


def vendor_links(request):
    return redirect("/wiki/vendor-links/", permanent=True)


def crosscut_overview(request):
    return redirect("/wiki/crosscut/how-crosscut-works/", permanent=True)
