from django.forms import ModelForm
from .models import Shed


class ShedForm(ModelForm):
    class Meta:
        model = Shed
        fields = "__all__"
