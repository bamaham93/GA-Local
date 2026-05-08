from django.shortcuts import render
from django.urls import reverse

from stores.helpers import is_management

from .models import VendorLink


def index(request):
    sections = [
        {
            "title": "How CrossCut Works",
            "desc": "App overview, item-to-inventory flow, shed statuses, serial formats, and new-hire orientation.",
            "href": reverse("reference:crosscut_overview"),
        },
        {
            "title": "EBMS",
            "desc": "POS/quoting/invoicing basics: daily flow, common tasks, and tips.",
            "href": reverse(
                "reference:ebms"
            ),  # swap for an internal page later, e.g. /reference/ebms/
        },
        {
            "title": "Shed Styles Overview",
            "desc": "Quick guide to A‑Frame, Cape Cod, Classic, etc.",
            "href": "#",
        },
        {
            "title": "Trim Packages",
            "desc": "Signature vs Deluxe (painted & vinyl).",
            "href": "#",
        },
        {
            "title": "Doors & Windows",
            "desc": "Common choices, sizes, and upgrade notes.",
            "href": "#",
        },
        {
            "title": "Accessories",
            "desc": "Vents, ramps, cupolas, workbenches, lofts.",
            "href": "#",
        },
        {
            "title": "Color Samples",
            "desc": "Painted, vinyl, shingles, shutters.",
            "href": "#",
        },
        {
            "title": "Delivery & Site Prep",
            "desc": "What customers should know; our process.",
            "href": "#",
        },
        {
            "title": "Vendor Links",
            "desc": "Quick access to vendor websites and resources.",
            "href": reverse("reference:vendor_links"),
        },
    ]
    return render(request, "reference/index.html", {"sections": sections})


def ebms(request):
    topics = [
        {
            "title": "Logging In",
            "desc": "How to access EBMS securely and select your company database.",
        },
        {
            "title": "Searching for a Customer",
            "desc": "Find customer records quickly using name, phone, or email.",
        },
        {
            "title": "Creating a Quote",
            "desc": "Step-by-step for building an accurate sales quote.",
        },
        {
            "title": "Converting to an Order",
            "desc": "Turn an approved quote into a sales order.",
        },
        {
            "title": "Taking Payment",
            "desc": "Process deposits, full payments, and record payment methods.",
        },
        {
            "title": "Printing & Emailing Docs",
            "desc": "Send invoices or quotes directly from EBMS.",
        },
        {
            "title": "Common Fixes",
            "desc": "Address price mismatches, inventory issues, and incorrect customer info.",
        },
        {
            "title": "Product Code",
            "desc": "How we read and construct product codes.",
            "href": "#product-code",
        },
        {
            "title": "Vendor Code Formats",
            "desc": "Breakdown of vendor-specific product code structures.",
            "href": "#vendor-codes",
        },
    ]

    vendor_codes = [
        {
            "vendor": "Berlin Gardens",
            "pattern": ("BG[MODEL]-[COLOR]  or  BG[MODEL]-[SLAT]/" "[FRAME]"),
            "details": [
                (
                    "BG (Prefix)",
                    "Internal prefix applied to all Berlin Gardens items for search/reporting.",
                ),
                (
                    "MODEL",
                    (
                        "Exact BG model/SKU (e.g., PATC2400 = Comfo-Back Adirondack; "
                        "PRET2122 = Round End Table 21×22; PLTS4800ZC = CasualBack "
                        "Double Swing; PCSG2644 = Comfo-Back Swivel Glider; "
                        "PCTG2400 = Comfo-Back Single Glider)."
                    ),
                ),
                ("COLOR", "Single color code (e.g., BW = Brazilian Walnut)."),
                (
                    "Two-Tone",
                    "Use SLAT/FRAME (e.g., BW/BLA = Brazilian Walnut slats on Black frame).",
                ),
            ],
            "examples": [
                (
                    "BGPATC2400-BW",
                    "Comfo-Back Adirondack • single-color Brazilian Walnut",
                ),
                (
                    "BGPATC2400-BW/BLA",
                    "Comfo-Back Adirondack • two-tone: Brazilian Walnut on Black frame",
                ),
                (
                    "BGPRET2122-BW",
                    "Round Poly End Table 21×22 • single-color Brazilian Walnut",
                ),
                (
                    "BGPLTS4800ZC-BW",
                    "CasualBack Double Swing • single-color Brazilian Walnut",
                ),
                (
                    "BGPCSG2644-BW",
                    "Comfo-Back Swivel Glider • single-color Brazilian Walnut",
                ),
                (
                    "BGPCTG2400-BW",
                    "Comfo-Back Single Glider • single-color Brazilian Walnut",
                ),
                # Optional two-tone variants:
                # ("BGPCSG2644-BW/BLA", "Comfo-Back Swivel Glider • two-tone: Brazilian Walnut on Black frame"),
                # ("BGPCTG2400-BW/BLA", "Comfo-Back Single Glider • two-tone: Brazilian Walnut on Black frame"),
            ],
        },
    ]

    # (If you already had product_code_examples in this view, keep them as-is.)
    return render(
        request,
        "reference/ebms.html",
        {
            "topics": topics,
            "vendor_codes": vendor_codes,
            # "product_code_examples": product_code_examples,  # include if you already defined it
        },
    )


def vendor_links(request):
    vendors = VendorLink.objects.select_related("manufacturer").prefetch_related(
        "manufacturer__lead_times"
    )

    if not is_management(request.user):
        vendors = vendors.filter(management_only=False)

    return render(request, "reference/vendor_links.html", {"vendors": vendors})


def crosscut_overview(request):
    return render(request, "reference/crosscut_overview.html")
