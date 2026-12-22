from django.db import models


class Store(models.Model):
    """A physical or logical store location (e.g. Marietta, Canton)."""

    name = models.CharField(max_length=100, unique=True)
    code = models.SlugField(
        max_length=20,
        unique=True,
        help_text="Short identifier used programmatically (e.g. 'marietta').",
    )
    stock_shed_target = models.PositiveIntegerField(
        default=0,
        help_text="Target number of stock sheds this store should keep in inventory.",
    )
    active = models.BooleanField(default=True)
    street_address = models.CharField(max_length=160, blank=True)
    city = models.CharField(max_length=80, blank=True)
    state = models.CharField(max_length=2, blank=True)
    postal_code = models.CharField(max_length=10, blank=True)
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Approximate latitude used by the Logistics Flow Map.",
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Approximate longitude used by the Logistics Flow Map.",
    )
    is_logistics_hub = models.BooleanField(
        default=False,
        help_text="This facility commonly receives freight before it moves to another store.",
    )
    default_logistics_hub = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="default_hub_destinations",
        help_text="Usual hub for freight headed to this facility. Leave blank for direct shipments.",
    )

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    @property
    def logistics_location(self):
        return ", ".join(value for value in [self.city, self.state] if value)

    @property
    def is_map_ready(self):
        return self.latitude is not None and self.longitude is not None


class MonthlyRevenue(models.Model):
    """Manual monthly revenue entry for a single store and calendar year."""

    store = models.ForeignKey(
        Store,
        on_delete=models.CASCADE,
        related_name="monthly_revenue",
        help_text="The store this revenue year belongs to.",
    )
    year = models.PositiveSmallIntegerField()
    jan = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    feb = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    mar = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    apr = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    may = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    jun = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    jul = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    aug = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    sep = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    oct = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    nov = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    dec = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    MONTH_FIELDS = [
        ("jan", "Jan"),
        ("feb", "Feb"),
        ("mar", "Mar"),
        ("apr", "Apr"),
        ("may", "May"),
        ("jun", "Jun"),
        ("jul", "Jul"),
        ("aug", "Aug"),
        ("sep", "Sep"),
        ("oct", "Oct"),
        ("nov", "Nov"),
        ("dec", "Dec"),
    ]

    class Meta:
        ordering = ["-year", "store__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["store", "year"],
                name="unique_monthly_revenue_store_year",
            )
        ]

    def __str__(self) -> str:
        return f"{self.store} revenue {self.year}"

    @property
    def annual_total(self):
        return sum((getattr(self, field) or 0) for field, _label in self.MONTH_FIELDS)


class CategoryRevenue(models.Model):
    """Monthly revenue for one imported report category."""

    store = models.ForeignKey(
        Store,
        on_delete=models.CASCADE,
        related_name="category_revenue",
    )
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    category = models.CharField(max_length=120)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-year", "-month", "category"]
        constraints = [
            models.UniqueConstraint(
                fields=["store", "year", "month", "category"],
                name="unique_category_revenue_store_month_category",
            )
        ]

    def __str__(self) -> str:
        return f"{self.store} {self.category} {self.month}/{self.year}"


class TimeCardEmployee(models.Model):
    """A person known to CrewClock, independent of a CrossCut login."""

    employee_code = models.CharField(max_length=40, unique=True, null=True, blank=True)
    name = models.CharField(max_length=160)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class TimeCardBatch(models.Model):
    """One imported (or manually started) Manager Time Card Review period."""

    source_filename = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        "auth.User", null=True, blank=True, on_delete=models.SET_NULL
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.source_filename or f"Time card batch {self.pk}"


class TimeCardEntry(models.Model):
    """An editable daily row with up to two worked segments."""

    batch = models.ForeignKey(
        TimeCardBatch, on_delete=models.CASCADE, related_name="entries"
    )
    employee = models.ForeignKey(
        TimeCardEmployee,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="time_card_entries",
    )
    employee_name = models.CharField(max_length=160, blank=True)
    work_date = models.DateField(null=True, blank=True)
    weekday = models.CharField(max_length=12, blank=True)
    start_1 = models.CharField(max_length=30, blank=True)
    end_1 = models.CharField(max_length=30, blank=True)
    start_2 = models.CharField(max_length=30, blank=True)
    end_2 = models.CharField(max_length=30, blank=True)
    reported_hours = models.DecimalField(
        max_digits=7, decimal_places=2, null=True, blank=True
    )
    reviewed = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["work_date", "employee_name", "sort_order", "pk"]

    def __str__(self):
        return f"{self.employee_name or 'Unassigned'} — {self.work_date or 'undated'}"


class TimeCardReport(models.Model):
    """Private original and immutable entry-to-page mapping, deleted with the review."""

    batch = models.OneToOneField(
        TimeCardBatch, on_delete=models.CASCADE, related_name="report"
    )
    original = models.BinaryField()
    layout = models.JSONField()
